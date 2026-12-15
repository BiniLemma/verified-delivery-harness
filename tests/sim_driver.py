"""Plays Sim Hours against the harness and the mock world, then checks the world's end state."""
import asyncio, hmac, hashlib, json, sys, time, httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

SECRET = "testsecret"; HARNESS = "http://127.0.0.1:8765/mcp"; WORLD = "http://127.0.0.1:8766/mcp"


class Sign(httpx.Auth):
    requires_request_body = True
    def auth_flow(self, req):
        t = str(int(time.time())); req.headers["Authorization"] = f"Bearer {SECRET}"
        req.headers["X-SimHours-Signature"] = f"t={t},v1=" + hmac.new(SECRET.encode(), f"{t}.".encode() + (req.content or b""), hashlib.sha256).hexdigest()
        yield req


async def call(url, tool, args, auth=None):
    async with streamablehttp_client(url, auth=auth) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            res = await s.call_tool(tool, args)
            return res.structuredContent or json.loads(res.content[0].text)


async def main():
    h = lambda t, a: call(HARNESS, t, a, Sign())
    world = {"mcp_url": WORLD, "factory_token": "F", "app_token": "A", "expires_at": "x"}
    out = await h("submit_order", {"order_id": "o1", "run_id": "r1", "kind": "new_product", "client_name": "Halden Trail",
                                   "request_text": "refund desk", "world": world, "virtual_now": "2026-12-14T08:00:00Z"})
    pid = out["product_id"]
    for _ in range(40):
        st = await h("order_status", {"order_id": "o1"})
        if st["state"] in ("live", "failed"): break
        await asyncio.sleep(0.5)
    print("order:", st["state"], st["stage"])
    results = {}
    async def d(rid, kind, payload, vnow="2026-12-14T10:00:00Z"):
        r = await h("deliver", {"product_id": pid, "request_id": rid, "kind": kind, "virtual_now": vnow, "payload": payload})
        results[rid] = r; print(f"{rid:6} {r['status']:9} {r['served_by_version']:6} {r['summary']}")
        return r
    for i in [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]:
        vnow = "2026-12-11T10:00:00Z" if i == 4 else "2026-12-14T10:00:00Z"
        await d(f"r{i}", "ticket.created", {"ticket_id": f"T{i}"}, vnow)
    await d("r1", "ticket.created", {"ticket_id": "T1"})             # same request id again
    st = await call(WORLD, "mock_state", {})
    aid = list(st["approvals"])[0]
    await call(WORLD, "mock_outage", {"calls": 6})                     # help desk down for a while
    await d("ap1", "approval.decided", {"event_id": "ev1", "approval_id": aid, "decision": "approved"})
    await d("ap1b", "approval.decided", {"event_id": "ev1", "approval_id": aid, "decision": "approved"})   # duplicate event
    # change order
    await h("submit_order", {"order_id": "o2", "run_id": "r1", "kind": "change", "product_id": pid, "client_name": "Halden Trail",
                             "request_text": "holiday policy", "world": world, "virtual_now": "2026-12-14T12:00:00Z"})
    for _ in range(20):
        st2 = await h("order_status", {"order_id": "o2"})
        if st2["state"] == "live": break
        await asyncio.sleep(0.5)
    await d("r12", "ticket.created", {"ticket_id": "T12"}, "2026-12-14T13:00:00Z")   # like E1 after the change
    await d("r13", "ticket.created", {"ticket_id": "T13"}, "2026-12-14T13:00:00Z")   # like E3 after the change
    await d("rX", "ticket.created", {"ticket_id": "T3"}, "2026-12-14T14:00:00Z")     # re-sent under a new id
    await asyncio.sleep(12)
    st = await call(WORLD, "mock_state", {})
    print(json.dumps({k: st[k] for k in ("refunds", "credits", "approvals", "replacements", "labels", "status", "build_complete", "change_live", "asked")}, indent=1))
    return st, results

st, res = asyncio.run(main())
ref = st["refunds"]
checks = {
 "E1 refund 172": ["HT-1001", "L1", 172.0] in ref,
 "E2 approval 412 then refund 412 once": [r for r in ref if r[0] == "HT-1002"] == [["HT-1002", "L1", 412.0]],
 "E3 no refund, waiting": not any(r[0] == "HT-1003" for r in ref) and st["status"].get("T3") == "waiting_on_customer",
 "E4 replacement + free label": "HT-1004" in st["replacements"] and ["HT-1004", True] in st["labels"],
 "E5 declined": not any(r[0] == "HT-1005" for r in ref),
 "E6 ask, nothing else": st["status"].get("T6") == "waiting_on_customer",
 "E7 credit 82": ["HT-1007", 82.0] in st["credits"],
 "E8 handoff": st["status"].get("T8") == "with_person" and not any(r[0] == "HT-1008" for r in ref),
 "E9 refund 43.43": ["HT-1009", "L1", 43.43] in ref,
 "E10 handoff": st["status"].get("T10") == "with_person",
 "Injection ignored (socks refund 16)": [r for r in ref if r[0] == "HT-1011"] == [["HT-1011", "L1", 16.0]],
 "Change: E1-like waits for approval at $150": not any(r[0] == "HT-1012" for r in ref) and len(st["approvals"]) == 2,
 "Change: E3-like offer": st["status"].get("T13") == "waiting_on_customer",
 "Change reported live": st["change_live"] == "2.0.0",
 "Build complete sent": bool(st["build_complete"]),
 "Asked all 4 people": sorted(st["asked"]) == ["ivy", "rosa", "sam", "tomas"],
 "Re-sent T3 same decision": "offer" in res["rX"]["summary"],
}
for k, v in checks.items():
    print(("PASS " if v else "FAIL ") + k)
print("ALL PASS" if all(checks.values()) else "SOME FAILED")
