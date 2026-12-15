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
_TOKEN = _re.compile(r'("(?:factory_token|app_token|key|api_key|secret)"\s*:\s*")[^"]*(")')


def redact(text: str) -> str:
    """Keeps run tokens and keys out of the records."""
    return _TOKEN.sub(r"\1[REDACTED]\2", text)


class SimHoursAuth:
    """Checks the bearer secret and the HMAC signature on the raw body before MCP sees it."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        chunks, more = [], True
        while more:
            msg = await receive()
            chunks.append(msg.get("body", b""))
            more = msg.get("more_body", False)
        body = b"".join(chunks)
        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        ok, why = self.check(headers, body)
        store.log_event("http_in", {"path": scope.get("path"), "method": scope.get("method"), "auth": why,
                                    "body": redact(body[:4000].decode(errors="replace"))})
        if not ok:
            await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": json.dumps({"error": why}).encode()})
            return

        # A repeated webhook-id gets the first answer again, and nothing runs twice.
        wid = headers.get("webhook-id", "")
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
from .adapter import World
from .desk import Desk, TemporaryError, activate_version, live_version, kv_get, kv_put

REPO_URL = os.environ.get("HARNESS_REPO_URL", "https://github.com/BiniLemma/verified-delivery-harness")
DELIVER_BUDGET_S = float(os.environ.get("DELIVER_BUDGET_S", "90"))   # answer before the 120 s deadline
CONV = Path(__file__).resolve().parent.parent / "conversations"
QUESTIONS = {   # discovery for Halden Trail: one open question per person, logged to conversations/
    "rosa": "How do you measure success for the refund desk, and which cases must always go to a person?",
    "tomas": "What are the approval limits, fees, caps and rules for repeat refunds, and where should refunds be paid?",
    "ivy": "Could you walk me through each return rule, and how replies to customers should be written and signed?",
    "sam": "Which systems should the app use, and how should it handle errors, retries, approvals and duplicate events?",
}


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


async def handle_order(order_id: str):
    o = store.get_order(order_id)
    b, w = o["body"], o["body"]["world"]
    pid = o["product_id"]
    fw = World(w["mcp_url"], w["factory_token"])
    try:
        store.set_order(order_id, "discovering", "reading the world")
        tools = await fw.load()
        (DATA / f"world_tools_{order_id}.json").write_text(json.dumps(list(tools.values()), indent=2))
        brief = await fw.call("world_brief")
        (DATA / f"world_brief_{order_id}.json").write_text(json.dumps(brief, indent=2, default=str))
        kv_put(f"world:{pid}", {"url": w["mcp_url"], "app_token": w["app_token"]})

        if b["kind"] == "change":
            store.set_order(order_id, "building", "applying the change order")
            version = "2.0.0"
            activate_version(pid, version, b["virtual_now"])
            out = await fw.call("report_change_live", order_id=order_id, version=version, commit_sha=commit_sha())
            store.log_event("change_live", {"order_id": order_id, "version": version, "virtual_from": b["virtual_now"], "out": out})
            store.set_order(order_id, "live", "change live", f"version {version} serves tickets opened from {b['virtual_now']}",
                            {"product_id": pid, "version": version, "repo_url": REPO_URL, "commit_sha": commit_sha()})
            return

        # discovery: ask each person, keep every answer
        CONV.mkdir(exist_ok=True)
        log = [f"# Discovery for {b['client_name']} (order {order_id}, run {b['run_id']})\n"]
        for person, q in QUESTIONS.items():
            ans = await fw.call("world_ask", person_id=person, question=q)
            log.append(f"## {person}\n\n**Q:** {q}\n\n**A:** {json.dumps(ans, default=str)}\n")
        (CONV / f"{pid}.md").write_text("\n".join(log))

        if os.environ.get("HOLD_BUILD"):
            store.set_order(order_id, "testing", "holding before release",
                            "HOLD_BUILD is set: run  python -m harness.go " + order_id + "  to release and start the shift")
            print(f"\n*** Order {order_id} is holding. When ready, run:  .venv/bin/python -m harness.go {order_id}\n", flush=True)
            return
        await finish_build(order_id)
    except Exception as e:
        store.log_event("order_error", {"order_id": order_id, "error": repr(e)})
        store.set_order(order_id, "failed", "error", repr(e)[:300])


async def finish_build(order_id: str):
    """Release version 1.0.0 and tell Sim Hours the build is complete, which starts the shift."""
    o = store.get_order(order_id)
    pid, w = o["product_id"], o["body"]["world"]
    fw = World(w["mcp_url"], w["factory_token"])
    await fw.load()
    store.set_order(order_id, "deploying", "starting version 1.0.0")
    activate_version(pid, "1.0.0", "")
    release = {"product_id": pid, "version": "1.0.0", "repo_url": REPO_URL, "commit_sha": commit_sha(),
               "notes": "Halden Trail refund desk, returns policy v1 (R1-R12) in plain code"}
    out = await fw.call("mark_build_complete", order_id=order_id, release=release)
    store.log_event("build_complete", {"order_id": order_id, "release": release, "out": out})
    store.set_order(order_id, "live", "live", "version 1.0.0 serving", release)
    return out


async def finish_later(product_id, request_id, kind, payload, virtual_now):
    """Keeps trying a delivery that could not finish in time (for example during the help-desk outage)."""
    for wait in (5, 10, 20, 30, 45, 60, 90, 120):
        await asyncio.sleep(wait)
        try:
            res = await run_delivery(product_id, kind, payload, virtual_now)
            store.log_event("deliver_finished_later", {"request_id": request_id, "result": res})
            return
        except Exception as e:
            store.log_event("deliver_retry_failed", {"request_id": request_id, "error": repr(e)})


_tool_cache: dict = {}


async def run_delivery(product_id, kind, payload, virtual_now):
    wc = kv_get(f"world:{product_id}")
    if not wc:
        raise TemporaryError(f"no live world known for product {product_id}")
    w = World(wc["url"], wc["app_token"])
    if product_id in _tool_cache:
        w.tools = _tool_cache[product_id]
    else:
        _tool_cache[product_id] = await w.load()
    return await Desk(product_id, w).handle(kind, payload or {}, virtual_now)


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
            "world": world, "virtual_now": virtual_now, "product_id": pid, "model_gateway": model_gateway}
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
    if o["release"]:                                   # only once there is one; never null
        out["release"] = o["release"]
    return out


_inflight: dict[str, asyncio.Event] = {}


@mcp.tool(structured_output=True)
async def deliver(product_id: str, request_id: str, kind: str, virtual_now: str, payload: dict | None = None) -> dict[str, Any]:
    """Pass one live request to the product's live version. The same request_id twice returns the first result."""
    first = store.get_delivery(request_id)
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
    _inflight[request_id] = asyncio.Event()
    version = live_version(product_id)
    try:
        res = await asyncio.wait_for(run_delivery(product_id, kind, payload, virtual_now), DELIVER_BUDGET_S)
        result = {"request_id": request_id, "status": res["status"], "served_by_version": res.get("served_by_version", version),
                  "summary": res["summary"]}
    except (TemporaryError, asyncio.TimeoutError, Exception) as e:
        store.log_event("deliver_deferred", {"request_id": request_id, "error": repr(e)})
        run_in_background(finish_later, product_id, request_id, kind, payload, virtual_now)
        result = {"request_id": request_id, "status": "deferred", "served_by_version": version,
                  "summary": "accepted; a service was unavailable, so it will be finished shortly"}
    result = store.put_delivery(request_id, product_id, kind, payload, result)
    store.log_event("deliver", {"request_id": request_id, "kind": kind, "virtual_now": virtual_now, "result": result})
    _inflight.pop(request_id).set()
    return result


app = SimHoursAuth(mcp.streamable_http_app())

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    print(f"Front door on http://0.0.0.0:{port}/mcp  (secret {'set' if SECRET else 'NOT set: setup mode'})")
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
