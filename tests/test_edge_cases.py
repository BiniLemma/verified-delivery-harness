"""A merged ticket gets no action; a refund the world refuses is handed to a person, not retried forever."""
import asyncio, uuid
from harness.desk import Desk


class FakeWorld:
    def __init__(self, ticket, order, refund_error=None):
        self.t, self.o, self.err, self.calls = ticket, order, refund_error, []

    async def call(self, name, **v):
        self.calls.append(name)
        if name == "helpdesk_get_ticket":
            return self.t
        if name == "payments_get_order":
            return self.o
        if name == "helpdesk_customer_returns":
            return {"count": 0}
        if name == "payments_refund" and self.err:
            return {"is_error": True, "error": self.err, "text": f"{self.err}: refused"}
        return {"ok": True}


ORDER = {"order_id": "O1", "customer": "c1", "email": "c1@x.com", "gift": False, "dispute_open": False, "delivered_on": "2026-12-01",
         "lines": [{"line_id": "L1", "sku": "S", "name": "Rain jacket", "paid": 18000, "list_price": 18000, "final_sale": False,
                    "refunded": 0, "credited": 0, "remaining": 18000, "kit_parts": []}]}


def test_merged_ticket_takes_no_action():
    w = FakeWorld({"ticket_id": "M1", "customer": "c1", "order_id": "O1", "text": "refund please, tags on", "merged_into": "T9"}, ORDER)
    res = asyncio.run(Desk("p-test-merge-" + uuid.uuid4().hex[:8], w).ticket({"ticket_id": "M1", "order_id": "O1"}, "2026-12-14T15:00:00Z"))
    assert res["status"] == "handled" and "merged" in res["summary"]
    assert not any(c in w.calls for c in ("helpdesk_reply", "payments_refund", "helpdesk_set_status"))


def test_refused_refund_goes_to_a_person():
    w = FakeWorld({"ticket_id": "R1", "customer": "c1", "order_id": "O1", "text": "Rain jacket, tags on, refund please."}, ORDER,
                  refund_error="exceeds_remaining")
    res = asyncio.run(Desk("p-test-refused-" + uuid.uuid4().hex[:8], w).ticket({"ticket_id": "R1", "order_id": "O1"}, "2026-12-14T15:00:00Z"))
    assert "with a person" in res["summary"] and w.calls.count("payments_refund") == 1
    assert "helpdesk_set_status" in w.calls
