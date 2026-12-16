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
        "What is the rule for repeat refunds?",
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
        "What should the customer be told when a ticket goes to a person?",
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


def plan_questions(people: list[dict], limit: int = 58) -> list[tuple[str, str]]:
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
