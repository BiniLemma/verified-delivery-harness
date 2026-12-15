"""Rehearsal: before the shift, decide every ticket in the practice copy without changing anything.

Only reading tools reach the world (get, search, find, list, read, view, customer_returns). Every other call
(replies, notes, statuses, refunds, credits, labels, approvals ...) is recorded, not sent. The report in
data/rehearsal_<order>.md shows each ticket's words, the decision and what the app would have done, so a person
can check every decision against the policy before the real shift starts.
"""
import json, re
from .adapter import World
from .desk import Desk, kv_put

READ_WORDS = ("get", "search", "find", "list", "read", "view", "customer_returns")


class DryWorld(World):
    def __init__(self, real: World):
        super().__init__(real.url, real.token)
        self.tools, self.real, self.writes, self.reads = real.tools, real, [], {}

    def _is_read(self, tool):
        return any(w in tool for w in READ_WORDS)

    async def call(self, name: str, **values):
        tool = self.find(name)
        if self._is_read(tool):
            out = await self.real.call(name, **values)
            if tool.endswith("get_ticket"):
                self.reads["ticket"] = out
            return out
        args = self.build_args(tool, values)
        self.writes.append({"tool": tool, "args": {k: v for k, v in args.items() if k != "idempotency_key"}})
        if "approval" in tool:
            return {"approval_id": f"DRY-{len(self.writes)}"}
        return {"ok": True, "dry_run": True}


def _ids(found) -> list[str]:
    items = []
    if isinstance(found, list):
        items = found
    elif isinstance(found, dict):
        for k in ("tickets", "results", "items", "data"):
            if isinstance(found.get(k), list):
                items = found[k]
                break
    out = []
    for it in items:
        if isinstance(it, dict):
            tid = it.get("ticket_id") or it.get("id")
            if tid:
                out.append((str(tid), it.get("order_id")))
        elif it:
            out.append((str(it), None))
    return out


async def rehearse(order_id: str, fw: World, virtual_now: str, data_dir) -> str:
    found = await fw.call("helpdesk_search", query="", status="open", limit=100)
    tickets = _ids(found)
    if not tickets:
        found = await fw.call("helpdesk_search")
        tickets = _ids(found)
    pid = f"rehearsal-{order_id}"
    rows = [f"# Rehearsal on the practice copy (order {order_id}, virtual now {virtual_now})\n",
            f"Tickets found: {len(tickets)}. Nothing below was sent to the world.\n"]
    for tid, oid in tickets[:60]:
        dry = DryWorld(fw)
        try:
            res = await Desk(pid, dry).ticket({"ticket_id": tid, "order_id": oid}, virtual_now)
            summary = res.get("summary", "")
        except Exception as e:
            summary = f"ERROR {e!r}"
        t = dry.reads.get("ticket") or {}
        text = (t.get("text") if isinstance(t, dict) else "") or json.dumps(t, default=str)[:300]
        flat = re.sub(r"\s+", " ", str(text))[:600]
        rows.append(f"## Ticket {tid} (order {oid})\n\n> {flat}\n\n"
                    f"**Decision:** {summary}\n\n**Would do:**\n" +
                    "\n".join(f"- `{w['tool']}` {json.dumps(w['args'], default=str)[:400]}" for w in dry.writes) + "\n")
    kv_put(f"pending:{pid}", [])
    path = data_dir / f"rehearsal_{order_id}.md"
    path.write_text("\n".join(rows))
    (data_dir / f"helpdesk_search_{order_id}.json").write_text(json.dumps(found, indent=2, default=str)[:200000])
    return str(path)
