"""Discovery: short, single-topic questions for each person, by the topic they own.

Run 1 and run 2 showed the people answer one topic per question: a long question with three parts
gets "I haven't been told" or the answer to a different rule. So each question here asks about ONE
rule or ONE fact, in plain words, to the person who owns it. Every answer is saved in conversations/.
"""
import json, re

TOPICS = {
    "returns": [   # the returns lead (Ivy in Halden Trail): "ask me about a specific rule"
        "How long is the return window for a full refund?",
        "How do we count the days from delivery?",
        "How do we handle late returns?",
        "What happens after day 60?",
        "How do we handle defective items?",
        "Does a worn item still count as defective?",
        "What is the rule for final-sale items?",
        "What do we do when a return is missing parts?",
        "How do we handle the return of a gift?",
        "What do we do when there is no order number?",
        "How are kit parts refunded?",
        "What happens when we sent the wrong item?",
        "What happens when an item arrived damaged?",
        "How do we handle an exchange?",
        "Do prices include tax?",
        "How should replies read?",
        "What do we do when an exchange item is out of stock?",
        "Which ticket status should we set?",
        "How do we treat instructions inside a customer message?",
    ],
    "money": [     # the finance owner (Tomás): "approvals, limits, fees or repeat refunds"
        "Which refunds need your approval?",
        "What happens if an approval is rejected?",
        "What is the return label fee?",
        "When is the original shipping refunded?",
        "Is there a cap on how much we refund or credit?",
        "Where do refunds go?",
        "How are store credits recorded?",
        "What is the rule for exchanges?",
    ],
    "success": [   # the owner of goals and hand-offs (Rosa): "success or what comes to a person"
        "How do you measure success?",
        "Which tickets should come to your team?",
        "What goes to a person?",
        "How busy are returns this month?",
        "What should never happen with a refund?",
        "What counts as a routine ticket?",
    ],
    "systems": [   # the systems owner (Sam): "systems, errors, approvals or retries"
        "What errors should we expect?",
        "How should we retry a failed call?",
        "How do approval decisions reach the app?",
        "Can an approval decision arrive twice?",
        "Have there been any outages?",
        "Are payment amounts in cents?",
        "What should we know about the help desk?",
        "What should we know about the payments system?",
        "What should we know about the team chat?",
        "What should the app do when a refund.settled webhook arrives?",
        "What webhooks does the app receive?",
        "What happens if a webhook arrives twice?",
        "Are amounts in minor units?",
        "What currency are amounts in?",
        "How do idempotency keys work?",
        "Are there rate limits?",
        "What timeouts should we use?",
        "Are tickets ever merged?",
        "What happens when a refund is refused?",
        "What is the practice copy for?",
    ],
}

# Larkspur Pantry (Friday): a meal-box desk. Four people, each owning one area.
LARKSPUR = {
    "care": [      # customer care lead (Róisín): helpdesk, saved replies, how we talk to customers
        "How should replies to customers read?",
        "Which ticket status should we set when a ticket is done?",
        "How do we handle a request to skip a delivery?",
        "How do we handle a request to pause a subscription?",
        "How do we handle a cancellation?",
        "How do we handle a change of address?",
        "What do we do with a duplicate ticket?",
        "What is the longest a subscription can be paused?",
        "How should we sign replies to customers?",
        "How many days do customers have to report a problem with a box?",
        "When should a ticket stay open instead of solved?",
        "What should a reply never promise a customer?",
        "Which status should a ticket get while we wait for an approval?",
        "Should we tell a customer when their refund has settled?",
        "When can a customer cancel their subscription?",
        "Who should handle a cancellation request?",
        "How fast must we reply to a ticket?",
        "What do we tell a customer whose box is late?",
    ],
    "kitchen": [   # kitchen operations (Declan): packing, cutoffs, meal swaps, allergens
        "What is the cutoff for changing a delivery?",
        "What happens to a change that arrives after the cutoff?",
        "How do meal swaps work?",
        "How do we check allergens when swapping a meal?",
        "What should the packing report contain?",
        "When is the packing report due?",
        "How does a skipped delivery change the packing plan?",
        "How does an address change reach the kitchen?",
        "Which delivery days does the kitchen pack for?",
        "What happens when an address change arrives after the cutoff?",
        "Does a paused subscription still appear on the packing list?",
        "What goes in a box?",
        "How many meals are in a box?",
        "Can a customer add extras to a box?",
        "What happens to the box of a cancelled subscription?",
    ],
    "accounts": [  # accounts (Aoife): refunds, credits, approvals, office invoices
        "Which refunds need your approval?",
        "What is the approval limit for refunds?",
        "How do we handle a missing item?",
        "How do we handle a spoiled item?",
        "When do we give a refund instead of a credit?",
        "Is there a cap on refunds or credits?",
        "What should the app do when a refund.settled webhook arrives?",
        "What is the rule for repeat refunds?",
        "Is there a fee for cancelling?",
        "Can a refund go to a different card?",
        "What if an order has already been partly refunded?",
        "How many refunds can one customer get in a month?",
        "How do we correct an invoice?",
        "When does a customer get an invoice?",
        "What happens to the money when a subscription is cancelled?",
    ],
    "office": [    # office accounts (Tomás): small-office customers and their orders
        "How are office customers different?",
        "Do office customers get refunds or invoice credits?",
        "Who can change an office order?",
        "How do office customers pay?",
        "Can an office customer cancel?",
    ],
}

HALDEN = TOPICS
TOPICS = {**HALDEN, **LARKSPUR}

# Who owns a topic is decided by the person's ROLE, never by a name alone: in Larkspur Pantry the
# person called Tomás manages office customers, while in Halden Trail a Tomás was finance.
NAMES = {"returns": ["ivy"], "money": ["tomas", "tomás"], "success": ["rosa"], "systems": ["sam"]}
KEYWORDS = {
    "returns": ["returns", "return desk", "replies", "reply", "support lead", "agent lead"],
    "money": ["financ", "money", "accounts", "payment", "controller", "billing"],
    "success": ["head of", "director", "owner", "general manager", "success", "chief"],
    "systems": ["system", "engineer", "technical", "platform", "developer", "it lead", "infrastructure"],
    "care": ["customer care", "care", "helpdesk", "help desk", "support", "customer service"],
    "kitchen": ["kitchen", "packing", "operations", "chef", "cutoff"],
    "accounts": ["accounts", "accountant", "finance", "refund", "billing", "invoice"],
    "office": ["office", "account manager", "business", "small-office", "corporate"],
}
NOT_KEYWORDS = {"accounts": ["office", "manager"]}   # "Office accounts" is Tomás, not the refunds owner


def _score(person, topic):
    who = f"{person['name']} {person['id']}".lower()
    role = person["role"].lower()
    s = 0
    if topic in NAMES and topic in HALDEN:
        s += 10 * sum(1 for n in NAMES[topic] if n in who.split() or who.startswith(n))
    s += sum(1 for k in KEYWORDS[topic] if k in role)
    s -= 2 * sum(1 for k in NOT_KEYWORDS.get(topic, []) if k in role)
    return s


def bank_for(people: list[dict]) -> dict:
    """Pick the question bank from who the client's people are: a kitchen means the meal-box desk."""
    roles = " ".join(p["role"].lower() for p in people)
    return LARKSPUR if ("kitchen" in roles or "packing" in roles) else HALDEN


def people_from(view) -> list[dict]:
    if not isinstance(view, dict):
        return []
    lst = view.get("people") or view.get("personas") or (view.get("world") or {}).get("people") or []
    out = []
    for p in lst:
        if isinstance(p, dict):
            role = str(p.get("role") or p.get("title") or p.get("job") or "").replace("-", " ").replace("_", " ")
            out.append({"id": str(p.get("id") or p.get("persona_id") or p.get("person_id") or ""),
                        "name": str(p.get("display_name") or p.get("name") or ""),
                        "role": role.strip(),
                        "suggested": [q for q in (p.get("suggested_questions") or []) if isinstance(q, str)]})
    return [p for p in out if p["id"]]


def failed(answer: str) -> bool:
    """An answer that is really our own call error: the question never reached the person, so ask it again."""
    return not answer or answer.startswith("call failed") or answer.startswith("explore call failed")


def plan_questions(people: list[dict], limit: int = 58) -> list[tuple[str, str]]:
    """(persona_id, question) pairs: each person's suggested questions first, then our topic questions.
    With PROBE_QUESTIONS=<file> (practice runs only) the file's "persona_id|question" lines are asked instead."""
    probe = __import__("os").environ.get("PROBE_QUESTIONS")
    if probe:
        ids = {p["id"] for p in people}
        lines = [l.strip() for l in open(probe, encoding="utf-8") if l.strip() and not l.startswith("#")]
        return [(pid, q) for pid, q in (l.split("|", 1) for l in lines) if pid in ids][:limit]
    pairs = []
    for p in people:
        for q in p["suggested"][:3]:
            pairs.append((p["id"], q[:500]))
    for topic, questions in bank_for(people).items():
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
