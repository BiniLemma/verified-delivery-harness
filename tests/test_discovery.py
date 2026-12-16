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
    assert "Which refunds need your approval?" in by["tomas"] and "Which tickets should come to your team?" in by["rosa"]
    assert "What do we do when there is no order number?" in by["ivy"] and "What errors should we expect?" in by["sam"]
    assert by["rosa"][0] == "What is the goal?" and len(qs) <= 58


def test_questions_are_short_and_single_topic():
    from harness.discovery import TOPICS
    for qs in TOPICS.values():
        for q in qs:
            assert len(q) <= 80 and q.count("?") == 1 and " and " not in q
