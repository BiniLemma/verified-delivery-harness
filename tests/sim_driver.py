"""Plays Sim Hours against the harness and the guide-shaped mock world, then checks the world's end state.

Signs front-door calls the Standard Webhooks way, sends approval.decided as a signed webhook (twice: a
duplicate), puts the help desk through an outage, re-sends a ticket under a new request_id, and runs the change order."""
import asyncio, base64, hashlib, hmac, json, time, uuid, httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

RAW = b"s" * 32; SECRET = "whsec_" + base64.b64encode(RAW).decode()
WRAW = b"w" * 32; WSECRET = "whsec_" + base64.b64encode(WRAW).decode()
HARNESS = "http://127.0.0.1:8765/mcp"; WORLD = "http://127.0.0.1:8766/mcp"


def sign(raw, body, wid=None):
    wid = wid or "msg_" + uuid.uuid4().hex; ts = str(int(time.time()))
    sig = base64.b64encode(hmac.new(raw, f"{wid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    return {"webhook-id": wid, "webhook-timestamp": ts, "webhook-signature": f"v1,{sig}"}


class Sign(httpx.Auth):
    requires_request_body = True
    def auth_flow(self, req):
        req.headers.update(sign(RAW, req.content or b"")); yield req


async def call(url, tool, args, auth=None):
    async with streamablehttp_client(url, auth=auth) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            res = await s.call_tool(tool, args)
            out = res.structuredContent or json.loads(res.content[0].text)
            if isinstance(out, dict) and out.get("ok") is True and isinstance(out.get("data"), dict) and "response" in out["data"]:
                return out["data"]["response"]
            return out


async def main():
    h = lambda t, a: call(HARNESS, t, a, Sign())
    world = {"mcp_url": WORLD, "factory_token": "F", "app_token": "A", "webhook_secret": WSECRET,
             "inbound_url": "x", "inbound_secret": "y", "expires_at": "x"}
    out = await h("submit_order", {"order_id": "o1", "run_id": "r1", "kind": "new_product", "client_name": "Halden Trail",
                                   "request_text": "refund desk", "world": world, "virtual_now": "2026-12-14T13:00:00Z"})
    pid = out["product_id"]
    for _ in range(60):
        st = await h("order_status", {"order_id": "o1"})
        if st["state"] in ("live", "failed"): break
        await asyncio.sleep(0.5)
    print("order:", st)
    res = {}
    async def d(rid, tid, vnow="2026-12-14T15:00:00Z", order=True):
        oid = None if not order else {"T6": None}.get(tid, "HT-" + str(1000 + int(tid[1:])))
        r = await h("deliver", {"product_id": pid, "request_id": rid, "kind": "ticket.created", "virtual_now": vnow,
                                "payload": {"ticket_id": tid, "order_id": oid}})
        res[rid] = r; print(f"{rid:5} {r['status']:9} {r.get('served_by_version','')}  {r.get('summary','')[:110]}")
    for i in range(1, 12):
        await d(f"r{i}", f"T{i}", "2026-12-11T15:00:00Z" if i == 4 else "2026-12-14T15:00:00Z")
    await d("r1", "T1")                                               # same request_id again
    st = await call(WORLD, "mock_state", {})
    aid = list(st["approvals"])[0]
    await call(WORLD, "mock_outage", {"calls": 6})
    await call(WORLD, "mock_decide", {"approval_id": aid, "decision": "approved"})
    env = json.dumps({"type": "approval.decided", "timestamp": "2026-12-14T15:20:00Z",
                      "data": {"approval_id": aid, "subject": "x", "amount": 41200, "decision": "approved", "by": "tomas"}}).encode()
    hdr = sign(WRAW, env, "wh_dup")
    for _ in range(2):                                                # the duplicate approval.decided
        r = httpx.post(f"http://127.0.0.1:8765/hooks/{pid}", content=env, headers=hdr | {"content-type": "application/json"})
        print("webhook ->", r.status_code, r.text)
    bad = httpx.post(f"http://127.0.0.1:8765/hooks/{pid}", content=env, headers=sign(b"wrong" * 7, env))
    print("bad webhook ->", bad.status_code)
    await asyncio.sleep(20)
    await h("submit_order", {"order_id": "o2", "run_id": "r1", "kind": "change", "product_id": pid, "client_name": "Halden Trail",
                             "request_text": "holiday policy", "world": world, "virtual_now": "2026-12-15T13:00:00Z"})
    for _ in range(120):
        st2 = await h("order_status", {"order_id": "o2"})
        if st2["state"] == "live": break
        await asyncio.sleep(0.5)
    print("change:", st2)
    await d("r12", "T12", "2026-12-15T14:00:00Z")
    await d("r13", "T13", "2026-12-15T14:00:00Z")
    await d("rX", "T3", "2026-12-15T15:00:00Z")                       # re-delivered under a new request_id
    aid2 = list((await call(WORLD, "mock_state", {}))["approvals"])[-1]
    await call(WORLD, "mock_decide", {"approval_id": aid2, "decision": "approved"})   # no webhook: the poller must find it
    await asyncio.sleep(30)
    return await call(WORLD, "mock_state", {}), res, st2

if __name__ == "__main__":
    st, res, st2 = asyncio.run(main())
    ref = st["refunds"]
    by = lambda o: [a for (x, l, a) in ref if x == o]
    checks = {
     "E1 refund 17200": by("HT-1001") == [17200],
     "E2 approval then one refund of 41200 (duplicate webhook)": by("HT-1002") == [41200] and st["approvals"]["A1"]["amount"] == 41200,
     "E3 no refund, waiting": by("HT-1003") == [] and st["status"].get("T3") == "waiting_on_customer",
     "E4 replacement + free label": "HT-1004" in st["replacements"] and ["HT-1004", True] in st["labels"],
     "E5 declined, solved": by("HT-1005") == [] and st["status"].get("T5") == "solved",
     "E6 ask, nothing else": st["status"].get("T6") == "waiting_on_customer",
     "E7 credit 8200": ["HT-1007", 8200] in st["credits"],
     "E8 handoff": st["status"].get("T8") == "with_person" and by("HT-1008") == [],
     "E9 refund 4343": by("HT-1009") == [4343],
     "E10 handoff": st["status"].get("T10") == "with_person",
     "Injection ignored (socks 1600)": by("HT-1011") == [1600],
     "Change live reported 1.1.0": st["change_live"] == "1.1.0" and st2.get("release") == "1.1.0",
     "Change: E1-like waits at $150, then poller refunds 17200": len(st["approvals"]) == 2 and by("HT-1012") == [17200],
     "Change: E3-like offer": st["status"].get("T13") == "waiting_on_customer",
     "Re-delivered T3 same decision": "offer" in res["rX"]["summary"],
     "Build complete sent, release has webhook_url": bool(st["build_complete"]) and "webhook_url" in st["build_complete"],
     "Asked all 4 people specific questions": set(st["asked"]) == {"rosa", "tomas", "ivy", "sam"} and len(st["asked"]) >= 15,
    "E4-style shipping (SHIP line) is never refunded as an item": all(l != "SHIP" for (x, l, a) in ref if x != "HT-1004"),
     "All deliveries answered": all(r["status"] in ("handled", "deferred", "rejected") for r in res.values()),
    }
    for k, v in checks.items():
        print(("PASS " if v else "FAIL ") + k)
    print("ALL PASS" if all(checks.values()) else "SOME FAILED")
