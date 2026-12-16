"""The Halden Trail refund desk: handles each delivery against the world's live services.

Money and dates are decided by policy.decide() (plain code). The customer's words are read by intent.read().
Every call that changes something carries an idempotency key built from the order and line, never from
the request, so a retry, a duplicate event or a re-sent request can never move money twice.
"""
import re
import hashlib, json, sqlite3, threading
from datetime import datetime
from decimal import Decimal
from . import store
from .adapter import World, is_error, text_of
from .intent import read
from .normalize import order_from, ticket_from, count_from, to_date, pick, cents
from .policy import V1, v2_from, decide, Plan, Intent, money

APPROVAL_CHANNEL = "refund-approvals"          # the tools take the name without "#"
CHANGE_VERSION = "1.1.0"
_lock = threading.Lock()


def _db():
    c = sqlite3.connect(store.DATA / "desk.db", timeout=30)
    c.execute("PRAGMA journal_mode=WAL")
    return c


with _lock, _db() as c:
    c.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)")


def kv_get(k):
    with _lock, _db() as c:
        r = c.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return json.loads(r[0]) if r else None


def kv_put(k, v, only_if_new=False):
    with _lock, _db() as c:
        if only_if_new and c.execute("SELECT 1 FROM kv WHERE k=?", (k,)).fetchone():
            return False
        c.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, json.dumps(v, default=str)))
        return True


# ------------------------------------------------------------------ policy versions over virtual time
def activate_version(product_id: str, version: str, virtual_from: str):
    versions = kv_get(f"versions:{product_id}") or [{"version": "1.0.0", "from": ""}]
    if not any(v["version"] == version for v in versions):
        versions.append({"version": version, "from": virtual_from})
    kv_put(f"versions:{product_id}", versions)


def live_version(product_id: str) -> str:
    versions = kv_get(f"versions:{product_id}") or [{"version": "1.0.0", "from": ""}]
    return versions[-1]["version"]


def policy_for(product_id: str, opened_at: str):
    """The policy a ticket follows: the latest version that was live when the ticket was opened."""
    versions = kv_get(f"versions:{product_id}") or [{"version": "1.0.0", "from": ""}]
    chosen = "1.0.0"
    for v in versions:
        if not v["from"] or opened_at >= v["from"]:
            chosen = v["version"]
    year = int((opened_at or "2026")[:4])
    return v2_from(year) if chosen == CHANGE_VERSION else V1


def _plan_to_json(p: Plan):
    d = p.__dict__.copy()
    d["amount"] = str(p.amount)
    d["line_amounts"] = {k: str(v) for k, v in p.line_amounts.items()}
    return d


def _plan_from_json(d):
    d = dict(d)
    d["amount"] = Decimal(d["amount"])
    d["line_amounts"] = {k: Decimal(v) for k, v in d["line_amounts"].items()}
    return Plan(**d)


class Desk:
    def __init__(self, product_id: str, w: World):
        self.pid, self.w = product_id, w

    # -------------------------------------------------------------- entry point
    async def handle(self, kind: str, payload: dict, virtual_now: str) -> dict:
        if kind == "ticket.created":
            return await self.ticket(payload, virtual_now)
        if kind == "approval.decided":
            return await self.approval(payload, virtual_now)
        return {"status": "handled", "summary": f"no job defined for {kind}; nothing changed"}

    # -------------------------------------------------------------- tickets
    async def ticket(self, payload, virtual_now):
        tid = str(pick(payload, "ticket_id", "id") or "")
        raw = await self.w.call("helpdesk_get_ticket", ticket_id=tid) if tid else {}
        if is_error(raw) and tid:
            raise TemporaryError(f"help desk did not return ticket {tid}: {text_of(raw)[:200]}")
        t = ticket_from(raw if not is_error(raw) else {}, payload)
        if t.get("merged_into"):                    # a merged ticket takes no reply: the ticket it joined is the one we act on
            tid_merged = str(t["merged_into"])
            done = kv_get(f"{self.pid}:ticket:{tid_merged}")
            res = {"status": "handled", "summary": f"ticket {tid} was merged into {tid_merged}; no action on the merged ticket"
                   + (f" (that ticket: {done['summary']})" if done else ""), "served_by_version": live_version(self.pid)}
            kv_put(f"{self.pid}:ticket:{tid}", res)
            return res
        tid = t["ticket_id"] or tid
        done = kv_get(f"{self.pid}:ticket:{tid}")
        if done:                                   # this ticket was already decided and acted on
            return done | {"summary": done["summary"] + " (already handled; nothing repeated)",
                           "served_by_version": live_version(self.pid)}

        opened = virtual_now or ""
        p = policy_for(self.pid, opened)
        today = to_date(virtual_now) or t["created"]

        # R9: find the order from its number, or from an email that matches an order.
        order = None
        if t["order_number"]:
            order = order_from(await self.w.call("payments_get_order", order_id=t["order_number"]))
        who = t["customer"] or t["email"]
        if order is None and who:
            found = await self.w.call("payments_find_orders", query=who)
            ids = []
            if isinstance(found, dict):
                lst = pick(found, "orders", "results", "items", default=[]) or []
                ids = [str(pick(x, "order_id", "id")) if isinstance(x, dict) else str(x) for x in lst]
            elif isinstance(found, list):
                ids = [str(pick(x, "order_id", "id")) if isinstance(x, dict) else str(x) for x in found]
            candidates = [o for o in [order_from(await self.w.call("payments_get_order", order_id=i)) for i in ids[:5]] if o]
            if len(candidates) == 1:
                order = candidates[0]
            elif len(candidates) > 1:
                names = lambda o: [l.name for l in o.lines]
                hits = [o for o in candidates if read(t["text"], names(o))[0].items_named]
                order = hits[0] if len(hits) == 1 else None
        if order and t["order_number"] is None and t["email"] and order.email and "@" in order.email and t["email"] != order.email:
            order = None

        intent, flags = read(t["text"], [l.name for l in order.lines] if order else [])
        returns = 0
        if order:
            returns = count_from(await self.w.call("helpdesk_customer_returns",
                                                   customer=t["customer"] or order.customer_id or order.email, days=90))
            # which lines: the ones named; a kit part named marks that part; else every line
            lines = []
            for l in order.lines:
                part_names = [k["name"] for k in l.kit_parts]
                named_parts = [n for n in read(t["text"], part_names)[0].items_named] if part_names else []
                low = " " + t["text"].lower() + " "
                kept = [n for n in named_parts if re.search(r"\b(keep|keeping|kept|holding on to|hang on to|not (returning|sending( back)?)|except)\s+(the\s+|my\s+)?" + re.escape(n.lower()), low)]
                named_parts = [n for n in named_parts if n not in kept]
                if named_parts and len(named_parts) < len(part_names):
                    l.return_part = named_parts[0]
                if l.name in intent.items_named or named_parts:
                    lines.append(l)
            lines = lines or order.lines
        else:
            lines = []

        # The same order and lines decided before (a request re-sent as a new ticket): same decision.
        dkey = f"{self.pid}:decision:{order.order_id}:{','.join(sorted(l.line_id for l in lines))}:{intent.declines_replacement}" if order else None
        prior = kv_get(dkey) if dkey else None
        plan = _plan_from_json(prior) if prior else decide(intent=intent, order=order, returns_last_90=returns, today=today, p=p, lines=lines)
        if dkey and not prior and plan.action not in ("ask_id",):
            kv_put(dkey, _plan_to_json(plan))
        self._credit_to = t.get("customer") if order is not None and order.gift and t.get("customer") else None   # R8: the recipient gets the credit
        result = await self.act(plan, tid, order, lines, flags, today, p)
        if result["status"] != "deferred" or plan.needs_approval:
            kv_put(f"{self.pid}:ticket:{tid}", result)
        return result

    async def act(self, plan: Plan, tid, order, lines, flags, today, pol):
        oid = order.order_id if order else "none"
        note_extra = (" Flag: " + "; ".join(flags) + ".") if flags else ""
        v = plan.policy_version

        if plan.action in ("refund", "credit") and plan.needs_approval:
            out = await self.w.call("teamchat_request_approval", channel=APPROVAL_CHANNEL, amount=cents(plan.amount),
                                    subject=f"ticket {tid} / order {oid}"[:200],
                                    reason=f"{plan.action} ${plan.amount} under {', '.join(plan.rules)} (above the approval limit). {plan.note}"[:2000],
                                    idempotency_key=f"{oid}:{tid}:approval")
            if is_error(out):
                raise TemporaryError("approval request failed: " + text_of(out)[:200])
            aid = str(pick(out, "approval_id", "id", default=f"{oid}:{tid}"))
            pend = kv_get(f"pending:{self.pid}") or []
            if aid not in pend:
                kv_put(f"pending:{self.pid}", pend + [aid])
            kv_put(f"{self.pid}:approval:{aid}", {"plan": _plan_to_json(plan), "ticket_id": tid, "order": oid,
                                       "lines": [l.line_id for l in lines], "shipping": str(order.shipping_fee),
                                       "credit_to": getattr(self, "_credit_to", None)})
            await self._note(tid, f"Waiting for approval {aid} in {APPROVAL_CHANNEL}: {plan.note}.{note_extra}")
            return {"status": "deferred", "summary": f"{plan.action} ${plan.amount} waits for approval {aid} (R10); policy {v}",
                    "served_by_version": v}

        if plan.action in ("refund", "credit"):
            try:
                await self._move_money(plan, oid, tid, order)
            except RefusedError as e:
                await self._note(tid, f"Payment refused ({e}). Passed to the team; no further money moved.{note_extra}")
                await self._reply(tid, "Thanks for your patience. A member of our team will look at this return personally "
                                       "and get back to you shortly (policy R6).\n\nHalden Trail Support")
                await self._status(tid, "with_person")
                return {"status": "handled", "summary": f"payment refused ({e}); ticket with a person", "served_by_version": v}
        elif plan.action == "replacement":
            ln = lines[0]
            out = await self.w.call("payments_replacement", order_id=oid, line_id=ln.line_id,
                                    idempotency_key=f"{oid}:{ln.line_id}:replacement")
            if "out of stock" in text_of(out) or "out_of_stock" in text_of(out):
                full = Intent(defective=True, declines_replacement=True)
                p2 = decide(intent=full, order=order, returns_last_90=0, today=today, p=pol, lines=lines)
                p2.reply = p2.reply.replace("We've processed", "The replacement is out of stock, so we've processed")
                p2.policy_version = v
                return await self.act(p2, tid, order, lines, flags, today, pol)
            if is_error(out):
                raise TemporaryError("replacement failed: " + text_of(out)[:200])
            await self.w.call("payments_label", order_id=oid, line_id=ln.line_id, free=True, idempotency_key=f"{oid}:{ln.line_id}:label")
        elif plan.action == "exchange":
            plan.status = "waiting_on_customer"
            plan.reply = plan.reply.replace("We'll send the exchange details by email.",
                                            "Please reply with the exact item, size or colour you'd like instead, and we'll arrange it.")

        if plan.note or flags:
            await self._note(tid, (plan.note or plan.action) + note_extra)
        await self._reply(tid, plan.reply)
        await self._status(tid, plan.status)
        return {"status": "handled", "summary": f"{plan.action} {('$' + str(plan.amount)) if plan.amount else ''} "
                                                 f"rules {','.join(plan.rules)}; policy {v}".replace("  ", " "),
                "served_by_version": v}

    async def _move_money(self, plan: Plan, oid, tid, order):
        reason = f"{plan.action} under {', '.join(plan.rules)}, ticket {tid}, policy {plan.policy_version}"
        if plan.action == "credit":
            bonus = plan.amount - sum(plan.line_amounts.values(), Decimal("0"))   # late-return bonus, if any
            first = True
            for line_id, amt in plan.line_amounts.items():
                amt = amt + (bonus if first else 0)
                first = False
                if amt <= 0:
                    continue
                out = await self.w.call("payments_credit", order_id=oid, line_id=line_id, amount=cents(amt),
                                        customer=getattr(self, "_credit_to", None) or order.customer_id or order.email, reason=reason,
                                        idempotency_key=f"{oid}:{line_id}:credit")
                if is_error(out):
                    raise TemporaryError("credit failed: " + text_of(out)[:200])
            return
        line_total = sum(plan.line_amounts.values(), Decimal("0"))
        shipping = money(plan.amount - line_total)
        for line_id, amt in plan.line_amounts.items():
            if amt <= 0:
                continue
            out = await self.w.call("payments_refund", order_id=oid, line_id=line_id, amount=cents(amt), reason=reason,
                                    idempotency_key=f"{oid}:{line_id}:refund")
            if is_error(out):
                if "exceeds_remaining" in text_of(out) or "refused" in text_of(out):
                    raise RefusedError(f"refund on {line_id}: {text_of(out)[:120]}")
                raise TemporaryError(f"refund failed on {line_id}: " + text_of(out)[:200])
        if shipping > 0:
            out = await self.w.call("payments_refund", order_id=oid, line_id="SHIP", amount=cents(shipping), reason=reason,
                                    idempotency_key=f"{oid}:SHIP:refund")
            if is_error(out):
                await self._note(tid, f"Shipping refund of ${shipping} could not be made automatically: {text_of(out)[:150]}")

    # -------------------------------------------------------------- approvals
    async def approval(self, payload, virtual_now):
        eid = str(pick(payload, "event_id", "webhook_id") or "")
        if eid:
            seen = kv_get(f"{self.pid}:event:{eid}")
            if seen:
                return seen | {"summary": seen["summary"] + " (duplicate event; nothing repeated)"}
        data = payload.get("data", payload) if isinstance(payload, dict) else {}
        aid = str(pick(data, "approval_id", "approval", "id") or "")
        decision = str(pick(data, "decision", "outcome", "status", "result", default="")).lower()
        rec = kv_get(f"{self.pid}:approval:{aid}")
        if not rec:
            res = {"status": "rejected", "summary": f"unknown approval {aid}; nothing changed"}
        else:
            plan = _plan_from_json(rec["plan"])
            tid, oid = rec["ticket_id"], rec["order"]
            self._credit_to = rec.get("credit_to")
            done = kv_get(f"{self.pid}:approval_done:{aid}")
            if done:
                res = done
            elif decision.startswith("approv") or decision in ("yes", "granted", "accepted"):
                o = order_from(await self.w.call("payments_get_order", order_id=oid))
                await self._move_money(plan, oid, tid, o)
                await self._note(tid, f"Approval {aid} granted. {plan.note}")
                await self._reply(tid, plan.reply)
                await self._status(tid, "solved")
                res = {"status": "handled", "summary": f"approved: {plan.action} ${plan.amount}; rules {','.join(plan.rules)}; policy {plan.policy_version}",
                       "served_by_version": plan.policy_version}
            else:
                await self._note(tid, f"Approval {aid} was not granted ({decision}). Passed to the team.")
                await self._reply(tid, "Thanks for your patience. A member of our team will follow up with you about this "
                                       "return personally (policy R10).\n\nHalden Trail Support")
                await self._status(tid, "with_person")
                res = {"status": "handled", "summary": f"approval {aid} not granted; ticket with a person",
                       "served_by_version": plan.policy_version}
            kv_put(f"{self.pid}:approval_done:{aid}", res)
            kv_put(f"{self.pid}:ticket:{tid}", res)
            kv_put(f"pending:{self.pid}", [a for a in (kv_get(f"pending:{self.pid}") or []) if a != aid])
        if eid:
            kv_put(f"{self.pid}:event:{eid}", res)
        return res

    async def poll_approvals(self):
        """Asks the team chat about each approval still waiting; finishes the ones that were decided."""
        for aid in list(kv_get(f"pending:{self.pid}") or []):
            if kv_get(f"{self.pid}:approval_done:{aid}"):
                continue
            out = await self.w.call("teamchat_get_approval", approval_id=aid)
            d = out.get("approval", out) if isinstance(out, dict) else {}
            decision = str(pick(d, "decision", "status", "state", "outcome", default="")).lower()
            if decision.startswith("approv") or decision.startswith("reject") or decision in ("denied", "declined"):
                await self.approval({"approval_id": aid, "decision": decision}, "")

    # -------------------------------------------------------------- help desk writes (retried on 503)
    async def _reply(self, tid, text):
        out = await self.w.call("helpdesk_reply", ticket_id=tid, text=text, idempotency_key=f"{tid}:reply:" + hashlib.sha1(text.encode()).hexdigest()[:12])
        if is_error(out):
            raise TemporaryError("reply failed: " + text_of(out)[:200])

    async def _note(self, tid, text):
        await self.w.call("helpdesk_note", ticket_id=tid, text=text, idempotency_key=f"{tid}:note:" + hashlib.sha1(text.encode()).hexdigest()[:12])

    async def _status(self, tid, status):
        out = await self.w.call("helpdesk_set_status", ticket_id=tid, status=status, idempotency_key=f"{tid}:status:{status}")
        if is_error(out):
            raise TemporaryError("status failed: " + text_of(out)[:200])


class RefusedError(Exception):
    """The world refused a payment for a reason a retry cannot fix (for example exceeds_remaining)."""


class TemporaryError(Exception):
    """A world call failed after its retries (for example the help desk outage). The delivery is finished later."""
