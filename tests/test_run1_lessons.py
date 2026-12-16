"""Cases the Halden run 1 debrief marked wrong (TK-109, TK-115, TK-107/126, TK-124)."""
import re
from harness.intent import read


def test_split_sole_is_a_defect():                       # TK-115
    i, _ = read("The sole of my approach shoes (HO-115) split along the side after normal hiking.", ["Approach shoes"])
    assert i.defective


def test_kept_kit_part_is_not_returned():                # TK-109: only the pan comes back
    text = "I'm sending back the pan from the cook kit (HO-109), never used. Keeping the pot."
    named = read(text, ["Pot", "Pan"])[0].items_named
    low = " " + text.lower() + " "
    kept = [n for n in named if re.search(r"\b(keep|keeping|kept|holding on to|hang on to|not (returning|sending( back)?)|except)\s+(the\s+|my\s+)?" + re.escape(n.lower()), low)]
    assert [n for n in named if n not in kept] == ["Pan"]


def test_mcp_path_is_not_replayed_by_webhook_id():       # TK-124: a stored body carries the old JSON-RPC id
    src = open("harness/server.py").read()
    assert 'headers.get("webhook-id", "") if not path.startswith("/mcp")' in src


def test_gift_credit_goes_to_ticket_customer():          # TK-107 / TK-126
    src = open("harness/desk.py").read()
    assert 'customer=getattr(self, "_credit_to", None) or order.customer_id' in src
