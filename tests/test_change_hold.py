"""A delivery that arrives during a change-over waits for the new version (at most SWITCH_HOLD_S), then is served."""
import asyncio, threading, time
from harness import server


def test_delivery_waits_for_the_switch(monkeypatch):
    hold = threading.Event()
    server._switching["p-hold"] = hold
    served = {}

    async def fake_run(pid, kind, payload, now):
        served["at"] = time.monotonic()
        return {"status": "handled", "summary": "ok", "served_by_version": "1.1.0"}
    monkeypatch.setattr(server, "run_delivery", fake_run)
    threading.Timer(0.5, hold.set).start()
    t0 = time.monotonic()
    out = asyncio.run(server.deliver("p-hold", "req-hold-1", "ticket.created", "2026-03-10T13:00:05Z", {"ticket_id": "LK-1"}))
    assert served["at"] - t0 >= 0.45
    assert out["status"] == "handled"
    server._switching.pop("p-hold")


def test_each_delivery_writes_a_ledger_line_with_its_lane(monkeypatch):
    import json
    from harness import factory, world

    async def fake_run(pid, kind, payload, now):
        st = world.STATS.get()
        st["world_calls"] += 3
        return {"status": "handled", "summary": "skip for 2026-W12", "served_by_version": "1.0.0"}
    monkeypatch.setattr(server, "run_delivery", fake_run)
    asyncio.run(server.deliver("p-lane", "LR-7", "ticket.created", "2026-03-09T07:00:00Z", {"ticket_id": "LR-7"}))
    asyncio.run(server.deliver("p-lane", "LK-7", "ticket.created", "2026-03-09T07:00:00Z", {"ticket_id": "LK-7"}))
    lines = [json.loads(l) for l in (factory.LEDGER / "p-lane.jsonl").read_text().splitlines()]
    assert [(l["request_id"], l["route"], l["world_calls"]) for l in lines] == [
        ("LR-7", "plain code, bulk lane", 3), ("LK-7", "plain code, priority lane", 3)]
