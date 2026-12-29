"""Тести інтерфейсу без браузера (streamlit.testing.v1.AppTest)."""

from streamlit.testing.v1 import AppTest

from tests.fixtures import CARD, REQUEST, script

SAVE = "Зберегти в базу знань"


def start(service) -> AppTest:
    at = AppTest.from_file("../streamlit_app.py", default_timeout=60)
    at.session_state["service"] = service
    return at.run()


def button(at: AppTest, label: str):
    return next((b for b in at.button if b.label == label), None)


def triage(at: AppTest, text: str = REQUEST) -> AppTest:
    at.text_area[0].input(text)
    return button(at, "Запустити тріаж").click().run()


def test_three_tabs_and_open_bugs(service):
    at = start(service)
    assert not at.exception
    assert [t.label for t in at.tabs] == [
        "Питання до бази знань",
        "Тріаж звернення",
        "Історія і метрики",
    ]
    assert len(at.dataframe[0].value) == 12


def test_chat_answer_with_sources(service):
    at = start(service)
    at.chat_input[0].set_value("Яка severity у подвійного платежу?").run()
    assert not at.exception
    assistant = [m for m in at.chat_message if m.name == "assistant"][-1]
    text = assistant.markdown[0].value
    assert "[Правила тріажу#Гроші та оплата](obsidian://open?vault=kb-vault" in text
    assert "Знайдені фрагменти" in text
    at.run()  # історія чату переживає перезапуск скрипта
    assert len(at.chat_message) == 2


def test_human_in_the_loop(service):
    at = triage(start(service))
    assert not at.exception
    assert any("Кроки відтворення" in md.value for md in at.markdown)
    assert button(at, SAVE).disabled
    at.checkbox[0].check().run()
    assert button(at, SAVE).disabled  # підтвердження без імені не досить
    at.text_input[0].input("Іваненко").run()
    button(at, SAVE).click().run()
    assert any("Збережено" in s.value for s in at.success)
    assert len(list((service.vault / "Inbox").glob("*.md"))) == 1
    assert button(at, SAVE) is None  # повторно зберегти не можна
    assert len(at.dataframe[0].value) == 13


def test_wrong_pair_blocks_export_and_save(service):
    at = triage(start(service))
    at.selectbox[1].select("P3").run()
    assert "S2 не може мати пріоритет P3" in at.error[0].value
    assert not at.get("download_button") or all(
        "bug" not in str(d) for d in at.get("download_button")
    )
    assert button(at, SAVE).disabled


def test_vague_report_offers_no_export(make_service):
    vague = {**CARD, "steps": [], "missing_info": ["Яку сторінку ви відкрили?"]}
    at = triage(start(make_service(script(card=[vague]))), "Нічого не працює, допоможіть!")
    assert any("Яку сторінку" in md.value for md in at.markdown)
    assert button(at, SAVE) is None and not at.selectbox


def test_session_limit(service):
    at = start(service)
    at.session_state["team_runs"] = 10
    at.run()
    assert button(at, "Запустити тріаж").disabled


def test_model_failure_is_reported(service):
    def broken(*_, **__):
        raise ConnectionError("Ollama is down")

    service.run_team = broken
    at = triage(start(service))
    assert not at.exception
    assert "Команда не завершила роботу" in at.error[0].value


def test_missing_configuration_is_reported(monkeypatch):
    monkeypatch.setenv("OBSIDIAN_VAULT", "/nonexistent")
    at = AppTest.from_file("../streamlit_app.py", default_timeout=60).run()
    assert not at.exception
    assert "Не вдалося запустити сервіс" in at.error[0].value
