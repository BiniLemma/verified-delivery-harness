from harness.discovery import people_from, plan_questions

VIEW = {"people": [
    {"id": "rosa", "display_name": "Rosa", "role": "Head of customer operations", "suggested_questions": ["What is the goal?"]},
    {"id": "tomas", "display_name": "Tomás", "role": "Finance lead", "suggested_questions": []},
    {"id": "ivy", "display_name": "Ivy", "role": "Returns desk lead", "suggested_questions": []},
    {"id": "sam", "display_name": "Sam", "role": "Systems engineer", "suggested_questions": []}]}


def test_routing_and_limits():
    qs = plan_questions(people_from(VIEW))
    by = {}
    for pid, q in qs:
        by.setdefault(pid, []).append(q)
        assert len(q) <= 500
    assert any("R10" in q for q in by["tomas"]) and any("R11" in q for q in by["rosa"])
    assert any("R9" in q for q in by["ivy"]) and any("503" in q for q in by["sam"])
    assert by["rosa"][0] == "What is the goal?" and len(qs) <= 40
