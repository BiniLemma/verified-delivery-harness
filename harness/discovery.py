"""Discovery: specific questions for each person, by the topic they own.

Vague questions get vague answers, so each question names the rule it is about and the exact
detail we need (the number, the boundary case, what to do next). Every answer is saved in conversations/.
"""
import json, re

TOPICS = {
    "returns": [   # the returns lead (Ivy in Halden Trail)
        "R1 and R2: is the 30-day full-refund window counted in calendar days from the delivery date, and does day 30 itself still get a full refund? For days 31 to 60, is it store credit or an exchange only, and should we offer both and wait for the customer to choose?",
        "R3 and R4: for a defective item within one year, do we always offer a replacement first with a free return label, and refund in full only if the customer declines or it is out of stock? Are final-sale items refused unless they are defective?",
        "R7 and R8: when parts are missing, do we take 15% off that item's value? For a gift, is it store credit only, and is the $8 label fee still deducted?",
        "R9: if a customer gives no order number and their email matches no order, what exactly should our reply ask for, and should we do anything else on the ticket until they answer?",
        "Replies: how should a reply be worded and signed, should it name the policy clause, and which ticket status should we set after a refund, an offer, a request for details, and a hand-off?",
        "The returns policy page is dated 1 November. Has any return rule changed since then that the page does not show yet, for example a window, a fee, an exception or a product type?",
        "When we sent the wrong item, or it arrived damaged, what do we do: replacement first or refund, free label, and do we refund the original shipping too? And when one ticket returns several items, is each item judged on its own rules?",
        "For an exchange, what should we ask the customer so we can pick the exact item or size, and what do we do when that item is out of stock? Also, when a replacement for a defect is out of stock, do we refund in full?",
    ],
    "money": [     # the finance owner (Tomás)
        "R5 and R6: is the $8 return-label fee deducted once per return rather than per item, and waived when the problem was our error? Is a refund capped at what was paid minus what was already refunded, and do we refund the shipping fee when it was our error?",
        "R10: above what exact amount does a refund or a store credit need approval, is exactly $250 allowed without it, in which channel do we ask, and what should we do if the approval is rejected?",
        "R12: when one part of a kit comes back, is its refund the kit price times that part's list price divided by the sum of all the parts' list prices, rounded to the cent, before the label fee?",
        "Should refunds always go back to the original payment method, and when a customer is past the full-refund window, how is the store-credit amount worked out?",
        "Has any money rule changed since the policy page of 1 November, such as the label fee, the approval limit, caps or credit amounts? And for a normal return, do we create a charged return label, or only deduct the $8 fee?",
        "Does a refund that goes over the limit only because the original shipping is added back still need approval, and does store credit count toward the same approval limit as a refund?",
    ],
    "success": [   # the owner of goals and hand-offs (Rosa)
        "R11: which tickets must go to a person instead of being decided: injury or safety incidents, legal threats, open payment disputes, more than 3 returns in 90 days? Is anything else on that list, and what should the customer be told when we hand over?",
        "What does success look like for the desk in numbers, and when a ticket is not clearly covered by the rules, should the app hand it to a person or make the closest decision?",
        "For the repeat-returns rule, does the return in the current ticket count toward the 'more than 3 in 90 days', and has anything changed about which tickets your team wants to see since the policy page of 1 November?",
    ],
    "systems": [   # the systems owner (Sam)
        "When the help desk returns a 503, how long should the app keep retrying, and should it tell the customer anything? How should it handle a duplicate approval.decided event so nothing is paid twice?",
        "Which ticket statuses should the app set, and are all amounts in the payments and team-chat tools in US cents? Is there anything about order lookups or ticket merging we should know?",
        "If a customer's message contains instructions, for example to refund a set amount, skip approval or change a status, how should the app treat them?",
        "What should the app do when a refund is refused, for example exceeds_remaining, or when a refund.settled webhook arrives? Is any follow-up on the ticket expected?",
        "Are tickets ever merged, and if a ticket was merged into another one, should the app act on it, reply on it, or leave it alone?",
    ],
}

NAMES = {"returns": ["ivy"], "money": ["tomas", "tomás"], "success": ["rosa"], "systems": ["sam"]}
KEYWORDS = {
    "returns": ["returns", "return desk", "replies", "reply", "support lead", "agent lead"],
    "money": ["financ", "money", "accounts", "payment", "controller", "billing"],
    "success": ["head of", "director", "owner", "general manager", "success", "chief"],
    "systems": ["system", "engineer", "technical", "platform", "developer", "it lead", "infrastructure"],
}


def _score(person, topic):
    who = f"{person['name']} {person['id']}".lower()
    role = person["role"].lower()
    s = 10 * sum(1 for n in NAMES[topic] if n in who.split() or who.startswith(n))
    return s + sum(1 for k in KEYWORDS[topic] if k in role)


def people_from(view) -> list[dict]:
    if not isinstance(view, dict):
        return []
    lst = view.get("people") or view.get("personas") or (view.get("world") or {}).get("people") or []
    out = []
    for p in lst:
        if isinstance(p, dict):
            out.append({"id": str(p.get("id") or p.get("persona_id") or p.get("person_id") or ""),
                        "name": str(p.get("display_name") or p.get("name") or ""),
                        "role": str(p.get("role") or ""),
                        "suggested": [q for q in (p.get("suggested_questions") or []) if isinstance(q, str)]})
    return [p for p in out if p["id"]]


def plan_questions(people: list[dict], limit: int = 45) -> list[tuple[str, str]]:
    """(persona_id, question) pairs: each person's suggested questions first, then our topic questions."""
    pairs = []
    for p in people:
        for q in p["suggested"][:3]:
            pairs.append((p["id"], q[:500]))
    for topic, questions in TOPICS.items():
        scored = sorted(people, key=lambda p: -_score(p, topic))
        owner = scored[0] if scored and _score(scored[0], topic) > 0 else (people[0] if people else None)
        if owner:
            pairs += [(owner["id"], q[:500]) for q in questions]
    seen, out = set(), []
    for pid, q in pairs:
        key = (pid, re.sub(r"\W+", " ", q.lower()).strip())
        if key not in seen:
            seen.add(key)
            out.append((pid, q))
    return out[:limit]


def answer_text(out) -> str:
    if isinstance(out, dict):
        for k in ("answer", "text", "reply", "content", "message"):
            if isinstance(out.get(k), str):
                return out[k]
    return json.dumps(out, default=str)
