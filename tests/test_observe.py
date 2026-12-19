import asyncio, json
from harness import observe as ob


def test_observe_reads_only_and_saves(tmp_path, monkeypatch):
    (tmp_path / "world_tools_o9.json").write_text(json.dumps([
        {"name": "helpdesk_get_ticket", "input_schema": {"properties": {"ticket_id": {"type": "string"}}, "required": ["ticket_id"]}},
        {"name": "subscription_skip", "input_schema": {"properties": {"order_id": {}}, "required": ["order_id"]}},
    ]))
    monkeypatch.setattr(ob, "DATA", tmp_path)
    monkeypatch.setattr(ob, "kv_get", lambda k: {"url": "https://w", "app_token": "A"})
    called = []

    async def fake(url, token, tool, args, retries=3, timeout=None):
        called.append((tool, args, token))
        return {"ticket_id": "T-1", "body": "please skip"}
    monkeypatch.setattr(ob.world, "call", fake)
    res = asyncio.run(ob.observe("p1", "r1", "ticket.created", {"ticket_id": "T-1", "order_id": "O-1"}, "2026-12-21T07:05:00Z"))
    assert res["status"] == "rejected"
    assert called == [("helpdesk_get_ticket", {"ticket_id": "T-1"}, "A")]          # the write tool is never called
    saved = list((tmp_path / "observed").glob("*.json"))
    assert len(saved) == 1 and "please skip" in saved[0].read_text()
