"""Граф команди: що змінилося порівняно з ЛР 3."""

from tests.fixtures import APPROVE, IMPACT_ANALYST, LEAD, REPRODUCER, REQUEST, script


def test_only_lead_sees_knowledge_base(service):
    service.run_team(REQUEST)
    for text in service.team_model.instructions:
        assert ("<fragment source=" in text) == (LEAD in text)


def test_remark_about_score_does_not_restart_the_team(make_service):
    lead = {**APPROVE, "decision": "REVISE", "comments": ["Має бути S2, а не S3", "Гроші втрачено"]}
    service = make_service(script(lead=[lead]))
    run = service.run_team(REQUEST)
    assert run.state["stop_reason"] == "approved" and run.state["triage"]["severity"] == "S2"
    assert service.team_model.calls.count(REPRODUCER) == 1


def test_remark_about_steps_still_returns_the_card(make_service):
    lead = {**APPROVE, "decision": "REVISE", "comments": ["Додай, що оплату натиснуто двічі"]}
    service = make_service(script(lead=[lead, APPROVE]))
    run = service.run_team(REQUEST)
    assert run.state["drafts"] == 2 and run.state["stop_reason"] == "approved"


def test_short_report_is_rejected_without_model(service):
    run = service.run_team("не працює")
    assert run.state["stop_reason"] == "rejected" and not run.is_bug
    assert service.team_model.calls == []
    assert "відхилено" in run.report


def test_contacts_do_not_reach_model(service):
    service.run_team(REQUEST + " Телефон +38 050 123 45 67, guest@example.com")
    texts = service.team_model.instructions
    assert all("guest@example.com" not in t and "123 45" not in t for t in texts)
    assert any(IMPACT_ANALYST in t for t in texts)
