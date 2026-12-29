"""Сервіс без мережі: підмінні моделі, лексичні ембединги, тимчасові БД."""

import json

import pytest

from tests.fixtures import APPROVE, CARD, LEAD, REQUEST, script

OK = {"reviewer": "Іваненко", "confirmed": True, "severity": "S2", "priority": "P1"}


def test_team_uses_knowledge_base_context(service):
    events = []
    run = service.run_team(REQUEST, on_event=events.append)
    assert "[[Правила тріажу#Гроші та оплата]]" in run.state["kb_context"]
    lead = next(i for i in service.team_model.instructions if LEAD in i)
    assert "подвійний платіж" in lead  # правило дійшло до керівника тріажу
    nodes = [e["node"] for e in events]
    assert nodes.index("retrieve_context") < nodes.index("reproducer")
    row = service.history.get(run.run_id)
    assert row["stop_reason"] == "approved" and row["llm_calls"] == 4


def test_only_real_sources_and_duplicates_are_reported(make_service):
    lead = {
        **APPROVE,
        "knowledge": ["[[Правила тріажу#Гроші та оплата]]", "[[Вигадана нотатка#Розділ]]"],
        "duplicate_of": "BR-99",
    }
    run = make_service(script(lead=[lead])).run_team(REQUEST)
    assert run.state["triage"]["knowledge"] == ["Правила тріажу#Гроші та оплата"]
    assert run.state["triage"]["duplicate_of"] == ""
    assert "Вигадана нотатка" not in run.report


def test_known_defect_is_marked_as_duplicate(make_service):
    request = "Вартість бронювання за три доби така сама, як за одну добу: записано 120, а не 360."
    service = make_service(script(lead=[{**APPROVE, "duplicate_of": "BR-02"}]))
    run = service.run_team(request)
    assert run.state["triage"]["duplicate_of"] == "BR-02"
    assert "Можливий повтор:** BR-02" in run.report


def test_similar_defects_come_from_search_not_from_model(service):
    request = "Вартість бронювання за три доби така сама, як за одну добу: записано 120, а не 360."
    run = service.run_team(request)  # керівник про повтор не згадав
    assert run.state["triage"]["duplicate_of"] == ""
    assert "BR-02 Вартість без урахування діб" in run.similar_defects
    assert "](obsidian://" in service.link_notes("[[BR-02 Вартість без урахування діб]]")


def test_ask_returns_verified_sources(service):
    answer = service.ask("Яка severity у подвійного платежу?")
    assert answer.invalid_citations == []
    assert "Правила тріажу#Гроші та оплата" in [s["label"] for s in answer.sources]
    assert "](obsidian://open?vault=kb-vault&file=" in answer.linked_text


def test_invented_citation_is_flagged(make_service):
    answer = make_service(answer="Так [[Політика повернення#Строк]].").ask("Який строк повернення?")
    assert answer.invalid_citations == ["Політика повернення#Строк"]
    assert "[[Політика повернення#Строк]]" in answer.linked_text  # посиланням не стало


def test_folder_in_citation_is_accepted(make_service):
    text = "S2 [[Супровід/Правила тріажу#Гроші та оплата]]."
    answer = make_service(answer=text).ask("Яка severity?")
    assert answer.invalid_citations == []
    assert "](obsidian://" in answer.linked_text


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"confirmed": False}, PermissionError),
        ({"reviewer": "  "}, ValueError),
        ({"severity": "S2", "priority": "P3"}, ValueError),
    ],
)
def test_save_requires_human_decision(service, vault, change, error):
    run = service.run_team(REQUEST)
    with pytest.raises(error):
        service.save_bug(run, **{**OK, **change})
    assert not (vault / "Inbox").exists()


def test_human_correction_is_saved_and_found_later(service):
    run = service.run_team(REQUEST)
    path = service.save_bug(run, **{**OK, "severity": "S3", "priority": "P2"})
    text = path.read_text(encoding="utf-8")
    assert path.parent.name == "Inbox" and path.name.startswith("WB-01")
    assert "severity: S3" in text and 'approved_by: "Іваненко"' in text
    details = json.loads(service.history.get(run.run_id)["details"])
    assert details["corrected"] is True and details["severity"] == "S2"
    # збережений дефект видно в таблиці та в контексті наступного запуску
    assert "WB-01" in [b["id"] for b in service.open_bugs()]
    assert "[[WB-01" in service.run_team(REQUEST).state["kb_context"]


def test_run_is_saved_once(service):
    run = service.run_team(REQUEST)
    service.save_bug(run, **OK)
    with pytest.raises(ValueError, match="вже збережено"):
        service.save_bug(run, **OK)


def test_question_to_reporter_is_not_a_bug(make_service):
    vague = {**CARD, "steps": [], "missing_info": ["Яку сторінку ви відкрили?"]}
    service = make_service(script(card=[vague]))
    run = service.run_team("Нічого не працює, допоможіть терміново!")
    assert not run.is_bug and "Яку сторінку" in run.report
    with pytest.raises(ValueError):
        service.export_bug(run, "S2", "P1")


def test_contacts_are_not_logged(service):
    run = service.run_team(REQUEST + " Моя пошта guest@example.com")
    assert "guest@example.com" not in service.history.get(run.run_id)["input"]


def test_open_bugs_are_sorted_and_filtered(service):
    bugs = service.open_bugs()
    assert len(bugs) == 12
    assert [b["priority"] for b in bugs] == sorted(b["priority"] for b in bugs)
    assert {b["priority"] for b in service.open_bugs(["P1"])} == {"P1"}
