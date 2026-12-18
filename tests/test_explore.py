import asyncio, json
from harness import explore as ex

TOOLS = {
    "view": {"name": "view", "input_schema": {}},
    "ask_person": {"name": "ask_person", "input_schema": {"properties": {"person_id": {}, "question": {}}, "required": ["person_id", "question"]}},
    "policy_list": {"name": "policy_list", "input_schema": {}},
    "policy_read": {"name": "policy_read", "input_schema": {"properties": {"page_id": {"type": "string"}}, "required": ["page_id"]}},
    "helpdesk_list_tickets": {"name": "helpdesk_list_tickets", "input_schema": {}},
    "helpdesk_get_ticket": {"name": "helpdesk_get_ticket", "input_schema": {"properties": {"ticket_id": {"type": "string"}}, "required": ["ticket_id"]}},
    "orders_get": {"name": "orders_get", "input_schema": {"properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}},
    "subscription_skip": {"name": "subscription_skip", "input_schema": {"properties": {"subscription_id": {}}, "required": ["subscription_id"]}},
    "subscription_change_address": {"name": "subscription_change_address", "input_schema": {}},
}
CALLED = []


async def fake_call(url, token, tool, args, retries=3, timeout=None):
    CALLED.append((tool, args))
    return {
        "policy_list": {"pages": [{"id": "cutoffs"}, {"id": "refunds"}]},
        "policy_read": {"text": f"Policy {args.get('page_id')}: details"},
        "helpdesk_list_tickets": {"tickets": [{"ticket_id": "T-1", "order_id": "O-9"}]},
        "helpdesk_get_ticket": {"ticket_id": "T-1", "order_id": "O-9", "body": "skip next week"},
        "orders_get": {"order_id": "O-9", "lines": {"L1": {"paid": 1200}}},
    }.get(tool, {"is_error": True, "error": "unexpected"})


def test_explore_reads_only_and_follows_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(ex.world, "call", fake_call)
    out = asyncio.run(ex.explore("ord1", "https://x", "tok", TOOLS, tmp_path))
    called = [t for t, _ in CALLED]
    assert "subscription_skip" not in called and "subscription_change_address" not in called   # writes never called
    assert "ask_person" not in called and "view" not in called
    assert ("helpdesk_get_ticket", {"ticket_id": "T-1"}) in CALLED and ("orders_get", {"order_id": "O-9"}) in CALLED
    pol = (out / "policies.md").read_text()
    assert "Policy cutoffs" in pol and "Policy refunds" in pol
    assert "subscription_skip  (write)" in (out / "tools.md").read_text()
    assert '"L1"' in (out / "samples.md").read_text()


def test_world_keeps_iserror_and_retries_only_temporary():
    from harness import world as w

    class R:
        def __init__(self, sc, err):
            self.structuredContent, self.isError, self.content = sc, err, []
    out = w._result_to_py(R({"refund_id": "R1"}, True))
    assert out["is_error"] is True and out["refund_id"] == "R1"
    assert w.is_temporary({"is_error": True, "error": "rate_limited"})
    assert w.is_temporary({"is_error": True, "error": "timeout"})
    assert not w.is_temporary({"is_error": True, "error": "not_found", "text": "service unavailable mentioned"})
    assert not w.is_temporary({"is_error": True, "error": "exceeds_paid"})
    assert not w.is_temporary({"ok": True})
