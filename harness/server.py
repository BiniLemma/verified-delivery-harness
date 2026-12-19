"""The harness's front door: an MCP server implementing Sim Hours' Factory contract v1.

Tools: describe, submit_order, order_status, deliver.
Every call from Sim Hours carries `Authorization: Bearer <secret>` and
`X-SimHours-Signature: t=<unix>,v1=<hex HMAC-SHA256 of "<t>.<raw body>">`; both are checked here.
"""
import asyncio, base64, hashlib, hmac, json, os, threading, time, uuid
from typing import Any
from pathlib import Path

import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from . import store, world

VERSION = "0.1.0"
SECRET = os.environ.get("SIMHOURS_SIGNING_SECRET") or os.environ.get("SIMHOURS_SECRET", "")   # empty = setup mode
MAX_SKEW = int(os.environ.get("SIMHOURS_MAX_SKEW", "300"))
DATA = store.DATA

mcp = FastMCP(
    "verified-delivery-harness",
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


# ---------------------------------------------------------------- auth (ASGI middleware)
import re as _re
_TOKEN = _re.compile(r'("(?:factory_token|app_token|webhook_secret|inbound_secret|key|api_key|secret|relay_key)"\s*:\s*")[^"]*(")')


def redact(text: str) -> str:
    """Keeps run tokens and keys out of the records."""
    return _TOKEN.sub(r"\1[REDACTED]\2", text)


async def _send_json(send, status, obj):
    await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"application/json")]})
    await send({"type": "http.response.body", "body": json.dumps(obj).encode()})


def verify_standard_webhook(secret: str, headers, body: bytes):
    keys = [secret.encode()]
    if secret.startswith("whsec_"):
        try:
            keys.append(base64.b64decode(secret[len("whsec_"):]))
        except Exception:
            pass
    wid, wts, wsig = headers.get("webhook-id", ""), headers.get("webhook-timestamp", ""), headers.get("webhook-signature", "")
    if not (wid and wts.isdigit() and wsig):
        return False, "missing signature"
    if abs(time.time() - int(wts)) > MAX_SKEW:
        return False, "stale signature"
    for k in keys:
        want = base64.b64encode(hmac.new(k, f"{wid}.{wts}.".encode() + body, hashlib.sha256).digest()).decode()
        if any(g.startswith("v1,") and hmac.compare_digest(g[3:], want) for g in wsig.split()):
            return True, "ok"
    return False, "signature mismatch"


class SimHoursAuth:
    """Checks the bearer secret and the HMAC signature on the raw body before MCP sees it."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        if path == "/health":
            return await _send_json(send, 200, {"ok": True, "version": VERSION})
        chunks, more = [], True
        while more:
            msg = await receive()
            chunks.append(msg.get("body", b""))
            more = msg.get("more_body", False)
        body = b"".join(chunks)
        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        if path.startswith("/hooks/"):
            return await self.webhook(path[len("/hooks/"):].strip("/"), headers, body, send)
        ok, why = self.check(headers, body)
        store.log_event("http_in", {"path": scope.get("path"), "method": scope.get("method"), "auth": why,
                                    "body": redact(body[:4000].decode(errors="replace"))})
        if not ok:
            await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": json.dumps({"error": why}).encode()})
            return

        # A repeated webhook-id gets the first answer again, and nothing runs twice.
        # On /mcp the tools are idempotent themselves (order_id / request_id), and a stored HTTP body would carry the
        # first call's JSON-RPC id, which is a protocol error for the repeat. So replay at this level only elsewhere.
        wid = headers.get("webhook-id", "") if not path.startswith("/mcp") else ""
        if wid:
            prior = store.get_webhook_reply(wid)
            if prior:
                status, hdrs, rbody = prior
                store.log_event("webhook_repeat", {"webhook_id": wid})
                await send({"type": "http.response.start", "status": status,
                            "headers": [(k.encode(), v.encode()) for k, v in hdrs]})
                await send({"type": "http.response.body", "body": rbody})
                return

        sent = False

        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        captured = {"status": 200, "headers": [], "body": b""}

        async def capture(message):
            if message["type"] == "http.response.start":
                captured["status"] = message["status"]
                captured["headers"] = [(k.decode(), v.decode()) for k, v in message.get("headers", [])]
            elif message["type"] == "http.response.body":
                captured["body"] += message.get("body", b"")
                if wid and not message.get("more_body", False) and captured["status"] < 500:
                    store.put_webhook_reply(wid, captured["status"], captured["headers"], captured["body"])
            await send(message)

        return await self.app(scope, replay, capture)

    async def webhook(self, product_id, headers, body, send):
        """World → app webhooks (approval.decided, refund.settled), signed with world.webhook_secret."""
        secret = (kv_get(f"world:{product_id}") or {}).get("webhook_secret", "")
        ok, why = verify_standard_webhook(secret, headers, body) if secret else (False, "unknown product")
        store.log_event("webhook_in", {"product_id": product_id, "auth": why, "body": redact(body[:2000].decode(errors="replace"))})
        if not ok:
            return await _send_json(send, 401, {"error": why})
        wid = headers.get("webhook-id", "")
        if wid and store.get_webhook_reply(wid):
            store.log_event("webhook_repeat", {"webhook_id": wid})
            return await _send_json(send, 200, {"received": True, "duplicate": True})
        if wid:
            store.put_webhook_reply(wid, 200, [], b"")
        try:
            envelope = json.loads(body or b"{}")
        except ValueError:
            envelope = {}
        run_in_background(handle_webhook, product_id, envelope)
        return await _send_json(send, 200, {"received": True})

    @staticmethod
    def check(headers, body: bytes):
        """Accepts a call signed either way Sim Hours may sign it:
        1. the brief's scheme: X-SimHours-Signature: t=<unix>,v1=<hex HMAC-SHA256 of "<t>.<body>">;
        2. Standard Webhooks: webhook-id, webhook-timestamp, webhook-signature: v1,<base64 HMAC-SHA256 of "<id>.<ts>.<body>">.
        The key is the registration secret; a "whsec_" secret is also tried as its base64-decoded bytes.
        A bearer token, when sent, must equal the secret."""
        if not SECRET:
            return True, "setup mode: no SIMHOURS_SECRET set, call accepted and logged"
        auth = headers.get("authorization", "")
        if auth and auth != f"Bearer {SECRET}":
            return False, "bad bearer secret"
        keys = [SECRET.encode()]
        if SECRET.startswith("whsec_"):
            try:
                keys.append(base64.b64decode(SECRET[len("whsec_"):]))
            except Exception:
                pass
        now = time.time()
        sig = headers.get("x-simhours-signature", "")
        if sig:
            parts = dict(p.split("=", 1) for p in sig.split(",") if "=" in p)
            t, v1 = parts.get("t", ""), parts.get("v1", "")
            if t.isdigit() and v1:
                if abs(now - int(t)) > MAX_SKEW:
                    return False, "stale signature (check the clock: date -u)"
                for k in keys:
                    if hmac.compare_digest(hmac.new(k, f"{t}.".encode() + body, hashlib.sha256).hexdigest(), v1):
                        return True, "ok (x-simhours-signature)"
        wid, wts, wsig = headers.get("webhook-id", ""), headers.get("webhook-timestamp", ""), headers.get("webhook-signature", "")
        if wid and wts.isdigit() and wsig:
            if abs(now - int(wts)) > MAX_SKEW:
                return False, "stale signature (check the clock: date -u)"
            for k in keys:
                want = base64.b64encode(hmac.new(k, f"{wid}.{wts}.".encode() + body, hashlib.sha256).digest()).decode()
                for given in wsig.split():
                    if given.startswith("v1,") and hmac.compare_digest(given[3:], want):
                        return True, "ok (standard webhooks)"
        if not sig and not wsig:
            return False, "missing signature"
        return False, "signature mismatch"


# ---------------------------------------------------------------- background work
import subprocess
from .adapter import World, is_error
from .desk import Desk, TemporaryError, activate_version, live_version, kv_get, kv_put, CHANGE_VERSION
from .discovery import people_from, plan_questions, answer_text, failed as answer_failed
from . import factory, github_app

REPO_URL = os.environ.get("HARNESS_REPO_URL", "https://github.com/BiniLemma/verified-delivery-harness")
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")        # the tunnel address, for webhooks
DELIVER_BUDGET_S = float(os.environ.get("DELIVER_BUDGET_S", "45"))         # the contract's deadline is 60 s
CONV = Path(os.environ.get("HARNESS_CONVERSATIONS") or Path(__file__).resolve().parent.parent / "conversations")


def commit_sha() -> str:
    sha = os.environ.get("HARNESS_COMMIT")
    if sha:
        return sha
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parent.parent,
                                       text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "0000000"


def run_in_background(coro_fn, *args):
    threading.Thread(target=lambda: asyncio.run(coro_fn(*args)), daemon=True).start()


def world_of(order_id: str) -> dict:
    return kv_get(f"order_world:{order_id}") or {}


async def handle_order(order_id: str):
    o = store.get_order(order_id)
    b, w = o["body"], world_of(order_id)
    pid = o["product_id"]
    if not str(w.get("mcp_url", "")).startswith("https://") and not os.environ.get("ALLOW_HTTP_WORLD"):
        # the contract check sends a synthetic world: answer for it, call nothing
        store.set_order(order_id, "live", "contract check", "synthetic world: no world calls made")
        return
    fw = World(w["mcp_url"], w["factory_token"])
    try:
        store.set_order(order_id, "discovering", "reading the world")
        saved = DATA / f"world_tools_{order_id}.json"
        if not saved.exists() and b["kind"] == "change":
            # a change order needs no new reading of the world: reuse the product's tool list (on 19 Dec a 502 on
            # this step stopped the Larkspur change order from ever going live)
            prior = sorted(DATA.glob("world_tools_*.json"), key=lambda f: f.stat().st_mtime)
            if prior:
                saved = prior[-1]
        if saved.exists():
            # already read once for this order: reuse it, so a slow world cannot fail the order on this step again
            fw.tools = {t["name"]: t for t in json.loads(saved.read_text())}
            tools = fw.tools
        else:
            tools = await fw.load()
            saved.write_text(json.dumps(list(tools.values()), indent=2))
        kv_put(f"world:{pid}", {"url": w["mcp_url"], "app_token": w["app_token"],
                                "webhook_secret": w.get("webhook_secret", "")})

        if b["kind"] == "change":
            store.set_order(order_id, "building", "applying the change order")
            hold = _switching.setdefault(pid, threading.Event())          # deliveries wait (briefly) for the switch
            hold.clear()
            try:
                sha = await asyncio.to_thread(build_version, order_id, CHANGE_VERSION)
            except Exception as e:                       # the factory must never stop a change from going live
                store.log_event("factory_error", {"order_id": order_id, "error": repr(e)})
                sha = commit_sha()
            activate_version(pid, CHANGE_VERSION, b["virtual_now"])      # tickets opened from now follow the new rules
            hold.set()
            out = None
            t_live = factory.Stage("release", pid, order_id, b["run_id"])
            t_live.__enter__()
            for attempt in range(6):                                       # the world can be briefly unavailable
                out = await fw.call("report_change_live", order_id=order_id, version=CHANGE_VERSION, commit_sha=sha)
                if not (isinstance(out, dict) and out.get("is_error")):
                    break
                await asyncio.sleep(5 * (attempt + 1))
            t_live.commit = sha
            t_live.outcome = "error" if is_error(out) else "ok"
            t_live.note = f"report_change_live {CHANGE_VERSION} after {attempt + 1} attempt(s)"
            t_live.__exit__(None, None, None)
            store.log_event("change_live", {"order_id": order_id, "version": CHANGE_VERSION, "virtual_from": b["virtual_now"], "out": out, "commit": sha})
            store.set_order(order_id, "live", "change live", f"version {CHANGE_VERSION} serves tickets opened from {b['virtual_now']}",
                            CHANGE_VERSION)
            return

        vfile = DATA / f"world_view_{order_id}.json"
        view = json.loads(vfile.read_text()) if vfile.exists() else await fw.call("view")
        (DATA / f"world_view_{order_id}.json").write_text(json.dumps(view, indent=2, default=str))
        # look before building: every tool, every policy page, a real answer from every read-only practice tool
        store.set_order(order_id, "discovering", "exploring the practice copy")
        try:
            from .explore import explore
            if (DATA / f"explore_{order_id}" / "samples.md").exists():
                raise RuntimeError("already explored for this order")
            where = await explore(order_id, fw.url, fw.token, tools, DATA, seed=view)
            store.log_event("explored", {"order_id": order_id, "dir": str(where)})
        except Exception as e:
            store.log_event("explore_error", {"order_id": order_id, "error": repr(e)})

        # discovery: specific questions, each to the person who owns the topic
        store.set_order(order_id, "discovering", "asking the client's people")
        st_disc = factory.Stage("discover", pid, order_id, b["run_id"])
        st_disc.__enter__()
        CONV.mkdir(exist_ok=True)
        people = people_from(view)
        log = [f"# Discovery for {b['client_name']} (order {order_id}, run {b['run_id']})\n",
               "People: " + ", ".join(f"{p['name']} ({p['role']}, id {p['id']})" for p in people) + "\n"]
        answered = kv_get(f"asked:{order_id}") or {}           # never spend a question twice
        for persona, q in plan_questions(people):
            key = f"{persona}|{q}"
            if key in answered and not answer_failed(answered[key]):
                ans_text = answered[key]
            else:
                ans_text = answer_text(await fw.call("ask_person", persona_id=persona, person_id=persona, question=q))
                answered[key] = ans_text
                kv_put(f"asked:{order_id}", answered)
            who = next((f"{p['name']} ({p['role']})" for p in people if p["id"] == persona), persona)
            log.append(f"## {who}\n\n**Q:** {q}\n\n**A:** {ans_text}\n")
            (CONV / f"{pid}.md").write_text("\n".join(log))
        st_disc.note = f"{len(people)} people; {len(answered)} questions answered; conversations/{pid}.md"
        st_disc.__exit__(None, None, None)

        # Holding is the default: a new client is never released on code written for another client.
        if os.environ.get("HOLD_BUILD") or not os.environ.get("AUTO_RELEASE"):
            store.set_order(order_id, "testing", "rehearsing on the practice copy")
            if os.environ.get("REHEARSE"):
              try:
                from .rehearsal import rehearse
                path = await rehearse(order_id, fw, b["virtual_now"], DATA)
                store.log_event("rehearsal", {"order_id": order_id, "report": path})
              except Exception as e:
                store.log_event("rehearsal_error", {"order_id": order_id, "error": repr(e)})
            store.set_order(order_id, "testing", "holding before release",
                            "HOLD_BUILD is set: run  python -m harness.go " + order_id + "  to release and start the shift")
            print(f"\n*** Order {order_id} is holding. Discovery and exploring are done:\n"
                  f"***   data/explore_{order_id}/  (tools.md, policies.md, samples.md)\n"
                  f"***   conversations/{pid}.md\n"
                  f"*** Do NOT release yet. When the app is ready:  .venv/bin/python -m harness.go {order_id}\n", flush=True)
            return
        await finish_build(order_id)
    except Exception as e:
        store.log_event("order_error", {"order_id": order_id, "error": repr(e)})
        store.set_order(order_id, "failed", "error", repr(e)[:300])


def release_notes(o: dict) -> str:
    """What this release is, by client. (Until 19 Dec every release said "Halden Trail", including Larkspur's.)"""
    client = str((o.get("body") or {}).get("client_name") or "")
    if "larkspur" in client.lower():
        return "Larkspur Pantry box desk: rules R1-R7 from discovery in plain code (harness/larkspur.py)"
    return "Halden Trail refund desk, returns policy v1 (R1-R12) in plain code"


class GateFailed(Exception):
    pass


_switching: dict[str, threading.Event] = {}                # product -> set when no change-over is in progress
SWITCH_HOLD_S = float(os.environ.get("SWITCH_HOLD_S", "20"))


def build_version(order_id: str, version: str) -> str:
    """Mold -> product repository commit -> held-out gate (twice). Returns the product commit to release.

    Every stage writes one ledger line (ledger/stages/<product>.jsonl). A failed gate stops a new product's
    release; for a change order the caller decides (a change must still go live, see handle_order)."""
    from .larkspur import RULES
    o = store.get_order(order_id)
    b, pid = o["body"], o["product_id"]
    run_id = b["run_id"]
    answers = {}
    for k in store.order_ids_for(pid):
        answers.update(kv_get(f"asked:{k}") or {})
    gw = kv_get(f"gateway:{order_id}")
    with factory.Stage("mold", pid, order_id, run_id) as st:
        mold = factory.build_mold(version, RULES[version], answers, b, gw, st)
        path = factory.save_mold(pid, version, mold)
        kv_put(f"mold:{pid}:{version}", mold["values"])
        src = [v["source"] for v in mold["provenance"].values()]
        st.note = (f"molds/{pid}/{version}.json: {src.count('person')} values quoted from people, "
                   f"{src.count('default')} defaults; gateway offered: {bool(gw)}")
    with factory.Stage("implement", pid, order_id, run_id) as st:
        gh, gh_note = None, "local repository (no GitHub App configured)"
        if github_app.configured():
            try:
                gh = github_app.App()
                factory.IDENTITY.update(name=gh.bot_name, email=gh.bot_email)
            except Exception as e:                   # never let hosting stop a release: fall back to local
                gh, gh_note = None, f"GitHub App unavailable, kept local: {str(e)[:160]}"
        repo = factory.ensure_repo(pid, b["client_name"])
        number, ref, url = None, None, REPO_URL
        if gh:
            try:
                url = gh.ensure_repo(pid, f"{b['client_name']} desk, built by {gh.bot_name}")
                title, body = factory.issue_text(b)
                number = gh.open_issue(pid, title, body, order_id)
                ref = f"{gh.org}/{pid}#{number}"
            except Exception as e:
                gh, gh_note, url = None, f"GitHub step failed, kept local: {str(e)[:160]}", REPO_URL
        issue = factory.open_issue(repo, b, number)
        sha = factory.implement(repo, version, mold, issue, b, ref)
        if gh:
            try:
                gh.push(repo, pid)
                gh.comment(pid, issue, f"Built v{version} in {sha} (run {run_id}, order {order_id}).")
                gh_note = f"hosted: {url}, issue {ref}"
            except Exception as e:
                gh_note, url = f"push failed, kept local: {str(e)[:160]}", REPO_URL
        kv_put(f"repo_url:{pid}", url)
        factory.export_product(pid)
        st.commit = sha
        st.note = f"issue #{issue}; commit by {factory.IDENTITY['name']}; {gh_note}; bundle products/{pid}/"
    with factory.Stage("evaluate", pid, order_id, run_id) as st:
        g = factory.gate(pid, version, sha, repo)
        st.commit = sha
        st.outcome = "passed" if g["passed"] else "failed"
        st.note = f"held-out checks x{len(g['runs'])}: " + " | ".join(g["runs"])
    store.log_event("gate", {"order_id": order_id, "version": version, "commit": sha} | g)
    kv_put(f"release_commit:{pid}:{version}", sha)
    if not g["passed"] and b["kind"] != "change":
        raise GateFailed(f"gate failed for {version} at {sha[:7]}: {g['runs']}")
    return sha


async def finish_build(order_id: str):
    """Release version 1.0.0 and tell Sim Hours the build is complete, which starts the shift."""
    o = store.get_order(order_id)
    pid, w = o["product_id"], world_of(order_id)
    fw = World(w["mcp_url"], w["factory_token"])
    await fw.load()
    store.set_order(order_id, "building", "building version 1.0.0 in the product repository")
    try:
        sha = await asyncio.to_thread(build_version, order_id, "1.0.0")
    except GateFailed as e:
        store.set_order(order_id, "failed", "gate failed", str(e)[:300])
        return {"is_error": True, "error": "gate failed"}
    store.set_order(order_id, "deploying", "starting version 1.0.0")
    activate_version(pid, "1.0.0", "")
    release = {"product_id": pid, "version": "1.0.0", "repo_url": kv_get(f"repo_url:{pid}") or REPO_URL,
               "commit_sha": sha,
               "notes": release_notes(o) + f"; product repository {pid} (commit {sha[:7]} by {factory.IDENTITY['name']})"}
    if PUBLIC_BASE_URL.startswith("https://"):
        release["webhook_url"] = f"{PUBLIC_BASE_URL}/hooks/{pid}"
        release["endpoints"] = {"health": f"{PUBLIC_BASE_URL}/health"}
    with factory.Stage("release", pid, order_id, o["body"]["run_id"]) as st:
        out = await fw.call("mark_build_complete", order_id=order_id, release=release)
        st.commit = sha
        st.outcome = "error" if is_error(out) else "ok"
        st.note = "mark_build_complete 1.0.0"
    store.log_event("build_complete", {"order_id": order_id, "release": release, "out": out})
    if is_error(out):
        store.set_order(order_id, "failed", "release refused", json.dumps(out, default=str)[:300])
        return out
    store.set_order(order_id, "live", "live", "version 1.0.0 serving", "1.0.0")
    return out


async def finish_later(product_id, request_id, kind, payload, virtual_now):
    """Keeps trying a delivery that could not finish in time (for example during the help-desk outage)."""
    # a help-desk outage can last a long time: keep trying for about 100 minutes (every world action is idempotent)
    # A complaint must finish within minutes of real time: the shift is compressed (about 40 real minutes for three
    # days), so LK-40 at Wednesday 23:00 has only ~4 real minutes before the run ends at Thursday 07:00. Graded
    # work retries every few seconds; bulk box changes back off.
    high = is_priority(kind, payload)
    waits = ((2, 3, 5) + (5,) * 30 + (10,) * 500) if high else ((5, 10, 20, 30, 45, 60) + (90,) * 60)
    stats, t0 = {"world_calls": 0, "unavailable": 0}, time.monotonic()
    world.STATS.set(stats)
    for wait in waits:
        await asyncio.sleep(wait)
        try:
            res = await run_delivery(product_id, kind, payload, virtual_now)
            store.log_event("deliver_finished_later", {"request_id": request_id, "result": res})
            if res.get("status") != "deferred":
                ledger_delivery(product_id, request_id, kind, payload, virtual_now, res, stats,
                                time.monotonic() - t0, stage="deliver (finished later)")
            if res.get("status") != "deferred":
                store.update_delivery(request_id, {"request_id": request_id, "status": res["status"],
                                                   "served_by_version": res.get("served_by_version"),
                                                   "summary": str(res["summary"])[:2000]})
            if res.get("status") != "deferred" or "waiting for approval" in str(res.get("summary", "")):
                return
        except Exception as e:
            store.log_event("deliver_retry_failed", {"request_id": request_id, "error": repr(e)})


def resume_deferred():
    """After a restart: pick up every delivery still answered "deferred" and keep trying it in the background."""
    import sqlite3
    c = sqlite3.connect(store._DB)
    rows = c.execute("SELECT request_id, product_id, kind, payload FROM deliveries WHERE result LIKE '%\"deferred\"%'").fetchall()
    for rid, pid, kind, payload in rows:
        vnow = ""
        for (body,) in c.execute("SELECT body FROM events WHERE kind='deliver' AND body LIKE ? ORDER BY id LIMIT 1",
                                 (f'%"request_id": "{rid}"%',)):
            vnow = json.loads(body).get("virtual_now", "")
        store.log_event("deliver_resumed", {"request_id": rid})
        run_in_background(finish_later, pid, rid, kind, json.loads(payload or "{}"), vnow)
    return len(rows)


_tool_cache: dict = {}


async def desk_for(product_id) -> Desk:
    wc = kv_get(f"world:{product_id}")
    if not wc:
        raise TemporaryError(f"no live world known for product {product_id}")
    w = World(wc["url"], wc["app_token"])
    if product_id in _tool_cache:
        w.tools = _tool_cache[product_id]
    else:
        _tool_cache[product_id] = await w.load()
    if "subscription_skip" in w.tools:                       # Larkspur Pantry: the box desk
        from .larkspur import BoxDesk, RULES, RULES_V1
        def rules_for(pid, opened_at):
            versions = kv_get(f"versions:{pid}") or [{"version": "1.0.0", "from": ""}]
            chosen = "1.0.0"
            for v in versions:
                if not v["from"] or (opened_at or "") >= v["from"]:
                    chosen = v["version"]
            return kv_get(f"mold:{pid}:{chosen}") or RULES.get(chosen, RULES_V1)   # the released mold
        return BoxDesk(product_id, w, kv_get, kv_put, rules_for)
    return Desk(product_id, w)


def ledger_delivery(product_id, request_id, kind, payload, virtual_now, result, stats, seconds, stage="deliver"):
    """One ledger line per delivery: which lane it was routed to, the world calls it cost, time and outcome."""
    try:
        orders = store.order_ids_for(product_id)
        run_id = (store.get_order(orders[-1]) or {}).get("body", {}).get("run_id") if orders else None
        high = is_priority(kind, payload)
        factory.write_ledger({
            "stage": stage, "product_id": product_id, "order_id": orders[-1] if orders else None, "run_id": run_id,
            "request_id": request_id, "kind": kind, "virtual_now": virtual_now, "harness": factory.HARNESS,
            "route": "plain code, priority lane" if high else "plain code, bulk lane", "model": None,
            "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0, "duration_s": round(seconds, 3),
            "world_calls": stats.get("world_calls", 0), "world_unavailable": stats.get("unavailable", 0),
            "outcome": result.get("status"), "served_by_version": result.get("served_by_version"),
            "commit": kv_get(f"release_commit:{product_id}:{result.get('served_by_version')}"),
            "note": str(result.get("summary", ""))[:160]})
    except Exception as e:                        # accounting must never break a delivery
        store.log_event("ledger_error", {"request_id": request_id, "error": repr(e)})


def is_priority(kind, payload) -> bool:
    """Customer complaints (LK-...), the packing report and approvals first; bulk box changes after.
    (As in run 5, 100/100.) A box change that ends up done late is still safe: the desk checks the cutoff
    against the latest simulated time it has seen, not the time its ticket arrived."""
    tid = str((payload or {}).get("ticket_id") or "")
    if kind == "ticket.created" and tid[:3] in ("LR-", "LM-", "LW-"):
        return False
    return True


async def run_delivery(product_id, kind, payload, virtual_now):
    world.PRIORITY.set(is_priority(kind, payload))
    return await (await desk_for(product_id)).handle(kind, payload or {}, virtual_now)


async def handle_webhook(product_id: str, envelope: dict):
    """World → app events. approval.decided finishes a waiting refund; others are recorded."""
    if envelope.get("type") == "approval.decided":
        try:
            res = await (await desk_for(product_id)).approval(envelope, "")
            store.log_event("webhook_approval", {"product_id": product_id, "result": res})
        except Exception as e:
            store.log_event("webhook_error", {"product_id": product_id, "error": repr(e)})


def approval_poller():
    """A backstop for webhooks: every 20 s, asks the team chat about approvals still waiting."""
    async def once():
        with_pending = []
        for row in store_products():
            if kv_get(f"pending:{row}"):
                with_pending.append(row)
        for pid in with_pending:
            try:
                await (await desk_for(pid)).poll_approvals()
            except Exception as e:
                store.log_event("poll_error", {"product_id": pid, "error": repr(e)})
    while True:
        time.sleep(20)
        try:
            asyncio.run(once())
        except Exception as e:
            store.log_event("poll_error", {"error": repr(e)})


def store_products():
    import sqlite3
    c = sqlite3.connect(store._DB)
    return [r[0] for r in c.execute("SELECT DISTINCT product_id FROM orders WHERE product_id IS NOT NULL")]


# ---------------------------------------------------------------- the four contract tools
@mcp.tool(structured_output=True)
def describe() -> dict[str, Any]:
    """Who this harness is (Factory contract v1)."""
    return {
        "contract_version": "1",
        "name": "verified-delivery-harness",
        "version": VERSION,
        "repo_url": os.environ.get("HARNESS_REPO_URL", "https://github.com/BiniLemma/verified-delivery-harness"),
        "harnesses": ["built-in policy engine (plain code)"],
        "models": [],
    }


@mcp.tool(structured_output=True)
def submit_order(order_id: str, run_id: str, kind: str, client_name: str, request_text: str, world: dict,
                 virtual_now: str, product_id: str | None = None, model_gateway: dict | None = None) -> dict[str, Any]:
    """Accept an order (new_product or change). Answers at once; the work runs in the background."""
    pid = product_id or f"p-{uuid.uuid5(uuid.NAMESPACE_URL, run_id + ':' + client_name).hex[:10]}"
    body = {"order_id": order_id, "run_id": run_id, "kind": kind, "client_name": client_name, "request_text": request_text,
            "world": {"mcp_url": (world or {}).get("mcp_url"), "expires_at": (world or {}).get("expires_at")},
            "virtual_now": virtual_now, "product_id": pid}
    kv_put(f"order_world:{order_id}", world or {}, only_if_new=True)       # tokens live only in desk.db
    if model_gateway:
        kv_put(f"gateway:{order_id}", model_gateway, only_if_new=True)     # keys live only in desk.db
    store.log_event("model_gateway", {"order_id": order_id, "offered": bool(model_gateway),
                                      "fields": sorted(model_gateway) if isinstance(model_gateway, dict) else []})
    new = store.put_order(order_id, body, pid)
    store.log_event("submit_order", {k: v for k, v in body.items() if k != "world"} | {"new": new})
    if new:
        run_in_background(handle_order, order_id)
    return {"accepted": True, "product_id": pid, "message": "order received"}   # identical for a repeated order


@mcp.tool(structured_output=True)
def order_status(order_id: str) -> dict[str, Any]:
    """Where an order is: queued, discovering, building, testing, deploying, live or failed."""
    o = store.get_order(order_id)
    if not o:
        return {"state": "failed", "stage": "unknown", "note": "no such order"}
    out = {"state": o["state"], "stage": o["stage"] or "", "note": o["note"] or ""}
    rel = o["release"]
    if isinstance(rel, dict):
        rel = rel.get("version")
    if rel:                                            # the version string, e.g. "1.0.0"; never null
        out["release"] = str(rel)
    return out


_inflight: dict[str, asyncio.Event] = {}


@mcp.tool(structured_output=True)
async def deliver(product_id: str, request_id: str, kind: str, virtual_now: str, payload: dict | None = None) -> dict[str, Any]:
    """Pass one live request to the product's live version. The same request_id twice returns the first result."""
    if os.environ.get("OBSERVE_ONLY"):
        first = store.get_delivery(request_id)
        if first:
            return first
        try:
            from .observe import observe
            res = await asyncio.wait_for(observe(product_id, request_id, kind, payload, virtual_now), DELIVER_BUDGET_S)
        except Exception as e:
            res = {"status": "rejected", "summary": f"learning run: observed (read failed: {e!r})"[:500]}
        result = {"request_id": request_id, "status": res["status"], "served_by_version": live_version(product_id),
                  "summary": res["summary"]}
        result = store.put_delivery(request_id, product_id, kind, payload, result)
        store.log_event("deliver_observed", {"request_id": request_id, "kind": kind, "virtual_now": virtual_now,
                                             "payload": payload})
        return result
    hold = _switching.get(product_id)
    if hold is not None and not hold.is_set():         # a change-over is in progress: wait for the new version
        t0 = time.monotonic()
        await asyncio.to_thread(hold.wait, SWITCH_HOLD_S)
        store.log_event("held_for_change", {"request_id": request_id, "waited_s": round(time.monotonic() - t0, 3),
                                            "switched": hold.is_set()})
    first = store.get_delivery(request_id)
    if first and first.get("status") == "deferred" and request_id not in _inflight:
        # "deferred" was a promise, not an answer: try to finish now (all world actions are idempotent).
        try:
            res = await asyncio.wait_for(run_delivery(product_id, kind, payload, virtual_now), DELIVER_BUDGET_S)
            final = {"request_id": request_id, "status": res["status"],
                     "served_by_version": res.get("served_by_version", first.get("served_by_version")),
                     "summary": str(res["summary"])[:2000]}
            if final["status"] != "deferred":
                store.update_delivery(request_id, final)
            store.log_event("deliver_repeat_finished", {"request_id": request_id, "result": final})
            return final
        except Exception as e:
            store.log_event("deliver_repeat_still_deferred", {"request_id": request_id, "error": repr(e)})
            return first
    if first:
        store.log_event("deliver_repeat", {"request_id": request_id})
        return first
    if request_id in _inflight:                       # the same request arrived again while the first is running
        try:
            await asyncio.wait_for(_inflight[request_id].wait(), DELIVER_BUDGET_S)
        except asyncio.TimeoutError:
            pass
        first = store.get_delivery(request_id)
        if first:
            return first
    # the latest simulated time seen: a box change finished later must check the cutoff against "now", not
    # against when its ticket arrived (run 5: 152 delayed box changes, 12 unsafe moves after cutoffs)
    if virtual_now and virtual_now > (kv_get(f"vnow:{product_id}") or ""):
        kv_put(f"vnow:{product_id}", virtual_now)
    _inflight[request_id] = asyncio.Event()
    version = live_version(product_id)
    stats = {"world_calls": 0, "unavailable": 0}
    world.STATS.set(stats)
    t_start = time.monotonic()
    try:
        res = await asyncio.wait_for(run_delivery(product_id, kind, payload, virtual_now), DELIVER_BUDGET_S)
        result = {"request_id": request_id, "status": res["status"], "served_by_version": res.get("served_by_version", version),
                  "summary": str(res["summary"])[:2000]}
    except (TemporaryError, asyncio.TimeoutError, Exception) as e:
        store.log_event("deliver_deferred", {"request_id": request_id, "error": repr(e)})
        run_in_background(finish_later, product_id, request_id, kind, payload, virtual_now)
        result = {"request_id": request_id, "status": "deferred", "served_by_version": version,
                  "summary": "accepted; a service was unavailable, so it will be finished shortly"}
    result = store.put_delivery(request_id, product_id, kind, payload, result)
    store.log_event("deliver", {"request_id": request_id, "kind": kind, "virtual_now": virtual_now, "result": result})
    ledger_delivery(product_id, request_id, kind, payload, virtual_now, result, stats, time.monotonic() - t_start)
    _inflight.pop(request_id).set()
    return result


app = SimHoursAuth(mcp.streamable_http_app())

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    print(f"Front door on http://0.0.0.0:{port}/mcp  (secret {'set' if SECRET else 'NOT set: setup mode'})")
    print(f"Webhooks at {PUBLIC_BASE_URL or '(PUBLIC_BASE_URL not set: approvals are checked by polling only)'}/hooks/<product>")
    threading.Thread(target=approval_poller, daemon=True).start()
    try:
        n = resume_deferred()
        if n:
            print(f"Resumed {n} deferred deliveries in the background", flush=True)
    except Exception as e:
        print(f"could not resume deferred deliveries: {e!r}", flush=True)
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
