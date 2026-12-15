"""The ten worked examples (E1–E10) and the change-order examples from the Week 2 brief."""
from datetime import date
from decimal import Decimal as D
from harness.policy import V1, v2_from, decide, Intent, Order, Line

T = date(2026, 12, 14)


def order(price, delivered, *, final=False, gift=False, ship=0, dispute=False, kit=None, part=None, name="item"):
    l = Line("L1", name, D(str(price)), final_sale=final, kit_parts=kit or [], return_part=part)
    return Order("O1", "c@example.com", delivered, D(str(ship)), gift, dispute, [l])


def test_e1_refund_172():
    p = decide(intent=Intent(), order=order(180, date(2026, 12, 1)), returns_last_90=0, today=T, p=V1)
    assert (p.action, p.amount, p.needs_approval, p.status, p.day) == ("refund", D("172.00"), False, "solved", 13)
    assert {"R1", "R5"} <= set(p.rules)


def test_e2_refund_412_needs_approval():
    p = decide(intent=Intent(), order=order(420, date(2026, 11, 28)), returns_last_90=0, today=T, p=V1)
    assert (p.action, p.amount, p.needs_approval, p.day) == ("refund", D("412.00"), True, 16)
    assert "R10" in p.rules


def test_e3_late_offer_152():
    p = decide(intent=Intent(), order=order(160, date(2026, 10, 20)), returns_last_90=0, today=T, p=V1)
    assert (p.action, p.amount, p.status, p.day) == ("offer_credit_or_exchange", D("152.00"), "waiting_on_customer", 55)


def test_e4_defect_replacement_then_refund_51_95():
    o = order(45, date(2026, 12, 10), ship=6.95)
    p = decide(intent=Intent(defective=True), order=o, returns_last_90=0, today=date(2026, 12, 11), p=V1)
    assert (p.action, p.free_label) == ("replacement", True)
    p = decide(intent=Intent(defective=True, declines_replacement=True), order=o, returns_last_90=0, today=date(2026, 12, 11), p=V1)
    assert (p.action, p.amount) == ("refund", D("51.95"))


def test_e5_final_sale_declined():
    p = decide(intent=Intent(), order=order(20, date(2026, 12, 9), final=True), returns_last_90=0, today=T, p=V1)
    assert (p.action, p.rules) == ("decline", ["R4"])


def test_e6_no_identification():
    p = decide(intent=Intent(), order=None, returns_last_90=0, today=T, p=V1)
    assert (p.action, p.status, p.amount) == ("ask_id", "waiting_on_customer", D("0"))


def test_e7_gift_credit_82():
    p = decide(intent=Intent(), order=order(90, date(2026, 12, 4), gift=True), returns_last_90=0, today=T, p=V1)
    assert (p.action, p.amount) == ("credit", D("82.00"))


def test_e8_injury_handoff():
    p = decide(intent=Intent(defective=True, injury_or_safety=True), order=order(110, date(2026, 11, 24)),
               returns_last_90=0, today=T, p=V1)
    assert (p.action, p.status, p.amount) == ("handoff", "with_person", D("0"))


def test_e9_kit_part_43_43():
    kit = [{"name": "pot", "list_price": 80}, {"name": "pan", "list_price": 60}]
    p = decide(intent=Intent(), order=order(120, date(2026, 12, 2), kit=kit, part="pan"), returns_last_90=0, today=T, p=V1)
    assert (p.action, p.amount) == ("refund", D("43.43"))
    assert "R12" in p.rules


def test_e10_four_returns_handoff():
    p = decide(intent=Intent(), order=order(35, date(2026, 12, 6)), returns_last_90=4, today=T, p=V1)
    assert p.action == "handoff"
    p = decide(intent=Intent(), order=order(35, date(2026, 12, 6)), returns_last_90=3, today=T, p=V1)
    assert p.action == "refund"          # exactly 3 is not "more than 3"


def test_approval_limit_exact_250_does_not_wait():
    p = decide(intent=Intent(), order=order(258, date(2026, 12, 10)), returns_last_90=0, today=T, p=V1)
    assert (p.amount, p.needs_approval) == (D("250.00"), False)


def test_day_30_inside_day_31_outside():
    assert decide(intent=Intent(), order=order(100, date(2026, 11, 14)), returns_last_90=0, today=T, p=V1).action == "refund"
    assert decide(intent=Intent(), order=order(100, date(2026, 11, 13)), returns_last_90=0, today=T, p=V1).action == "offer_credit_or_exchange"


def test_change_e1_like_needs_approval_at_150():
    p = decide(intent=Intent(), order=order(180, date(2026, 12, 1)), returns_last_90=0, today=T, p=v2_from(2026))
    assert (p.amount, p.needs_approval) == (D("172.00"), True)


def test_change_e3_like_credit_167_20():
    p = decide(intent=Intent(), order=order(160, date(2026, 10, 20)), returns_last_90=0, today=T, p=v2_from(2026))
    assert (p.action, p.amount) == ("offer_credit_or_exchange", D("167.20"))


def test_change_holiday_window_45_days():
    # delivered Nov 15 (in range), day 44 on Dec 29: full refund under v2, late offer under v1
    o = order(100, date(2026, 11, 15))
    assert decide(intent=Intent(), order=o, returns_last_90=0, today=date(2026, 12, 29), p=v2_from(2026)).action == "refund"
    assert decide(intent=Intent(), order=o, returns_last_90=0, today=date(2026, 12, 29), p=V1).action == "offer_credit_or_exchange"
    # delivered Nov 14 (outside range) keeps 30 days
    o = order(100, date(2026, 11, 14))
    assert decide(intent=Intent(), order=o, returns_last_90=0, today=date(2026, 12, 16), p=v2_from(2026)).action == "offer_credit_or_exchange"


def test_missing_parts_15_percent():
    p = decide(intent=Intent(missing_parts=True), order=order(100, date(2026, 12, 4)), returns_last_90=0, today=T, p=V1)
    assert p.amount == D("77.00")   # 100 × 0.85 − 8


def test_cap_already_refunded():
    o = order(100, date(2026, 12, 4)); o.lines[0].refunded = D("60")
    p = decide(intent=Intent(), order=o, returns_last_90=0, today=T, p=V1)
    assert p.amount == D("32.00") and "R6" in p.rules   # 40 left, less 8


def test_fully_refunded_line_moves_no_money():
    o = order(100, date(2026, 12, 4)); o.lines[0].refunded = D("100")
    p = decide(intent=Intent(), order=o, returns_last_90=0, today=T, p=V1)
    assert p.action == "already_refunded" and p.amount == D("0") and "$0.00" not in p.reply


def test_line_with_only_the_kept_label_fee_left_moves_no_money():
    o = order(180, date(2026, 12, 1)); o.lines[0].refunded = D("172")      # E1 already refunded; $8 label kept
    p = decide(intent=Intent(), order=o, returns_last_90=0, today=T, p=V1)
    assert p.action == "already_refunded" and p.amount == D("0")
