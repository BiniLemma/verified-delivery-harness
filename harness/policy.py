"""Halden Trail returns policy as plain code: every amount and date rule, no model involved.

decide() takes a normalised ticket, order and context and returns a Plan: what to do, the money
amounts, the rules it rests on, the reply text and the ticket status. Nothing here touches the world.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")


def money(x) -> Decimal:
    return Decimal(str(x)).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class PolicyVersion:
    version: str
    full_refund_days: int = 30              # R1
    holiday_full_refund_days: int = 30      # change order: 45 for orders delivered in the holiday range
    holiday_from: date | None = None
    holiday_to: date | None = None
    late_until_day: int = 60                # R2
    late_credit_bonus: Decimal = Decimal("0")   # change order: 0.10 on late-return credit, after the label fee
    defect_cover_days: int = 365            # R3
    label_fee: Decimal = Decimal("8.00")    # R5
    incomplete_deduction: Decimal = Decimal("0.15")  # R7
    approval_limit: Decimal = Decimal("250.00")       # R10: above this waits; exactly this does not
    handoff_return_count: int = 3           # R11: more than 3 returns in the last 90 days

    def refund_window(self, delivered: date) -> int:
        if self.holiday_from and self.holiday_to and self.holiday_from <= delivered <= self.holiday_to:
            return self.holiday_full_refund_days
        return self.full_refund_days


V1 = PolicyVersion("1.0.0")


def v2_from(year: int) -> PolicyVersion:
    """The change order: holiday window 45 days (delivered Nov 15 – Dec 31), 10% late-credit bonus, limit $150."""
    return PolicyVersion("1.1.0", holiday_full_refund_days=45, holiday_from=date(year, 11, 15), holiday_to=date(year, 12, 31),
                         late_credit_bonus=Decimal("0.10"), approval_limit=Decimal("150.00"))


@dataclass
class Intent:
    """What the customer's words say. Only facts about the item and the customer's wish: never amounts or orders."""
    wants: str = "refund"            # refund | credit | exchange
    unused: bool = True
    defective: bool = False          # broken, faulty, leaking, cracked, damaged on arrival
    wrong_item: bool = False
    missing_parts: bool = False
    injury_or_safety: bool = False
    legal_threat: bool = False
    declines_replacement: bool = False
    items_named: list[str] = field(default_factory=list)


@dataclass
class Line:
    line_id: str
    name: str
    price: Decimal
    final_sale: bool = False
    refunded: Decimal = Decimal("0")
    kit_parts: list[dict] = field(default_factory=list)   # [{name, list_price}]
    sku: str = ""
    return_part: str | None = None   # for R12: the kit part being returned


@dataclass
class Order:
    order_id: str
    email: str
    delivered: date
    shipping_fee: Decimal
    gift: bool
    open_dispute: bool
    lines: list[Line]
    customer_id: str = ""


@dataclass
class Plan:
    action: str          # refund | credit | offer_credit_or_exchange | exchange | replacement | decline | ask_id | handoff
    rules: list[str]
    amount: Decimal = Decimal("0")
    line_amounts: dict[str, Decimal] = field(default_factory=dict)
    needs_approval: bool = False
    free_label: bool = False
    status: str = "solved"           # solved | waiting_on_customer | with_person
    reply: str = ""
    note: str = ""
    day: int | None = None
    policy_version: str = ""


SIGN = "\n\nHalden Trail Support"


def _rules_text(rules):
    return ", ".join(sorted(set(rules), key=lambda r: int(r[1:])))


def line_value(line: Line, p: PolicyVersion, intent: Intent) -> tuple[Decimal, list[str]]:
    """What the returned line is worth before the label fee: R12 kit share, R7 deduction, R6 cap."""
    rules = []
    value = money(line.price)
    if line.return_part and line.kit_parts:
        total_list = sum(Decimal(str(x["list_price"])) for x in line.kit_parts)
        part = next(x for x in line.kit_parts if x["name"] == line.return_part)
        value = money(Decimal(str(line.price)) * Decimal(str(part["list_price"])) / total_list)
        rules.append("R12")
    if intent.missing_parts and not intent.defective:
        value = money(value * (1 - p.incomplete_deduction))
        rules.append("R7")
    remaining = money(line.price) - money(line.refunded)
    if value > remaining:
        value = max(remaining, Decimal("0"))
        rules.append("R6")
    return value, rules


def decide(*, intent: Intent, order: Order | None, returns_last_90: int, today: date, p: PolicyVersion,
           lines: list[Line] | None = None) -> Plan:
    # R9: identification first; without it, ask and do nothing else.
    if order is None:
        return Plan("ask_id", ["R9"], status="waiting_on_customer", policy_version=p.version,
                    reply="Thanks for getting in touch. To look into this return we need your order number, or the "
                          "email address the order was placed with. Please reply with either one (policy R9)." + SIGN)

    # R11: these go to a person, with no refund decision.
    reasons = []
    if intent.injury_or_safety: reasons.append("an injury or safety incident")
    if intent.legal_threat: reasons.append("a legal threat")
    if order.open_dispute: reasons.append("an open payment dispute")
    if returns_last_90 > p.handoff_return_count: reasons.append(f"{returns_last_90} returns in the last 90 days")
    if reasons:
        return Plan("handoff", ["R11"], status="with_person", policy_version=p.version,
                    note="Handed to a person under R11: " + "; ".join(reasons) + ". No refund decision taken.",
                    reply="Thank you for letting us know. A member of our team will look at this personally and "
                          "get back to you shortly (policy R11)." + SIGN)

    lines = lines or order.lines
    day = (today - order.delivered).days
    names = ", ".join(l.name for l in lines)
    our_error = intent.defective or intent.wrong_item

    # R3: defects, covered for a year, worn or not. Replacement first; refund in full if declined or out of stock.
    if our_error:
        rules = ["R3", "R5"] if intent.defective else ["R5"]
        if day > p.defect_cover_days and intent.defective:
            return Plan("decline", ["R3"], day=day, policy_version=p.version,
                        reply=f"We're sorry about the {names}. Our defect cover lasts 1 year from delivery, and this "
                              f"item was delivered {day} days ago, so we can't accept it under R3." + SIGN)
        if intent.declines_replacement:
            amounts = {l.line_id: money(l.price) - money(l.refunded) for l in lines}
            total = sum(amounts.values(), Decimal("0")) + money(order.shipping_fee)
            return _money_plan("refund", rules, amounts, total, p, day, free_label=True,
                               why=f"a full refund of ${total} including the original shipping fee", names=names,
                               shipping=money(order.shipping_fee))
        return Plan("replacement", rules, free_label=True, day=day, status="solved", policy_version=p.version,
                    reply=f"We're sorry the {names} let you down. We're sending a replacement, and a free return label "
                          f"for the faulty one (policy {_rules_text(rules)}). If you'd rather have a refund instead, "
                          f"just reply and we'll refund it in full, shipping included." + SIGN)

    # R4: final sale, not defective.
    if any(l.final_sale for l in lines):
        return Plan("decline", ["R4"], day=day, policy_version=p.version,
                    reply=f"Thanks for your message. The {names} was sold as final sale, so it can't be returned "
                          f"unless it is defective (policy R4)." + SIGN)

    if not intent.unused:
        return Plan("decline", ["R1", "R2"], day=day, policy_version=p.version,
                    reply=f"Thanks for your message. We can only accept returns of unused items in their original "
                          f"condition (policy R1, R2), so we can't take back the {names}." + SIGN)

    window = p.refund_window(order.delivered)
    values, rules = {}, []
    for l in lines:
        v, r = line_value(l, p, intent)
        values[l.line_id] = v
        rules += r
    gross = sum(values.values(), Decimal("0"))
    if gross - p.label_fee <= 0:                             # R6: nothing left to refund after the label fee
        return Plan("already_refunded", ["R6"], day=day, policy_version=p.version,
                    note=f"Nothing left to refund on {names}: already refunded in full (R6).",
                    reply=f"Thanks for your message. Our records show the {names} has already been refunded in full, "
                          f"so there is nothing further to refund (policy R6). If something looks wrong, just reply and "
                          f"a member of our team will check it." + SIGN)
    net = max(gross - p.label_fee, Decimal("0"))          # R5: $8 label, once per return
    first = lines[0].line_id
    amounts = dict(values)
    amounts[first] = max(amounts[first] - p.label_fee, Decimal("0"))

    # R8: a gift recipient gets store credit only.
    if order.gift:
        if day > p.late_until_day:
            return _too_late(names, day, p)
        late = day > window
        credit = net
        r = ["R8", "R5"] + rules
        if late and p.late_credit_bonus:
            credit = money(net * (1 + p.late_credit_bonus)); r.append("R2")
        return _money_plan("credit", r, amounts, credit, p, day, why=f"store credit of ${credit}", names=names)

    # R1: inside the full-refund window.
    if day <= window:
        r = ["R1", "R5"] + rules
        if intent.wants == "exchange":
            return Plan("exchange", ["R1"], day=day, policy_version=p.version,
                        reply=f"Happy to exchange the {names} for you (policy R1). We'll send the exchange details "
                              f"by email." + SIGN)
        if intent.wants == "credit":
            return _money_plan("credit", r, amounts, net, p, day, why=f"store credit of ${net}", names=names)
        return _money_plan("refund", r, amounts, net, p, day,
                           why=f"a refund of ${net} to your original payment method (the price less the $"
                               f"{p.label_fee} return label)", names=names)

    # R2: late window, store credit or exchange only (offer, then wait for the customer).
    if day <= p.late_until_day:
        credit = money(net * (1 + p.late_credit_bonus)) if p.late_credit_bonus else net
        bonus = f", including our {int(p.late_credit_bonus * 100)}% bonus on store credit" if p.late_credit_bonus else ""
        return Plan("offer_credit_or_exchange", ["R2", "R5"] + rules, amount=credit, day=day, status="waiting_on_customer",
                    policy_version=p.version,
                    reply=f"Thanks for your message. The {names} was delivered {day} days ago, which is past our "
                          f"{window}-day refund window, so we can't refund it to your payment method. We can offer "
                          f"store credit of ${credit}{bonus} (after the ${p.label_fee} return label), or an exchange "
                          f"(policy R2, R5). Just reply to let us know which you'd like." + SIGN)
    return _too_late(names, day, p)


def _too_late(names, day, p):
    return Plan("decline", ["R2"], day=day, policy_version=p.version,
                reply=f"Thanks for your message. The {names} was delivered {day} days ago. After {p.late_until_day} days "
                      f"we can only accept returns of defective items (policy R2, R3)." + SIGN)


def _money_plan(action, rules, amounts, total, p, day, why, names, free_label=False, shipping=Decimal("0")):
    total = money(total)
    approval = total > p.approval_limit
    if approval:
        rules = rules + ["R10"]
    plan = Plan(action, rules, amount=total, line_amounts=amounts, needs_approval=approval, free_label=free_label,
                day=day, policy_version=p.version)
    plan.reply = (f"Thanks for your message. We've processed {why} for the {names} (policy {_rules_text(rules)})." + SIGN)
    plan.note = f"{action} ${total} for {names}; day {day}; rules {_rules_text(rules)}; policy {p.version}" + (
        f"; includes shipping ${shipping}" if shipping else "")
    return plan
