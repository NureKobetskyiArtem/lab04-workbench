"""Демонстраційний режим і юзабіліті-сесія."""

import json

from streamlit.testing.v1 import AppTest

from tests.usability import REPORT, TASKS


def button(at: AppTest, label: str):
    return next(b for b in at.button if b.label == label)


def test_session_records_what_really_happened():
    at = AppTest.from_file("demo_app.py", default_timeout=90).run()
    assert not at.exception
    button(at, "Почати").click().run()

    button(at, "Почати задачу").click().run()
    at.chat_input[0].set_value("Яку severity отримує подвійний платіж?").run()
    assert "S2" in at.chat_message[-1].markdown[0].value
    button(at, "Виконано").click().run()

    button(at, "Почати задачу").click().run()
    at.text_area[0].input(REPORT)
    button(at, "Запустити тріаж").click().run()
    assert any("Кроки відтворення" in md.value for md in at.markdown)
    button(at, "Виконано").click().run()

    button(at, "Почати задачу").click().run()
    button(at, "Виконано").click().run()  # учасник помилився: нічого не збережено

    for radio in at.radio:
        radio.set_value(3)
    button(at, "Завершити").click().run()
    assert not at.exception
    result = json.loads(at.code[0].value)
    assert [result["tasks"][t[0]]["done"] for t in TASKS] == [True, True, False]
    assert result["tasks"]["UC4"]["said_done"] is True
    assert result["sus"] == [3] * 10


def test_unknown_report_is_not_answered_with_foreign_card():
    at = AppTest.from_file("demo_app.py", default_timeout=90).run()
    at.text_area[0].input("Кондиціонер у номері гуде всю ніч, вимкнути його не можна.")
    button(at, "Запустити тріаж").click().run()
    assert any("Це демонстрація без моделі" in md.value for md in at.markdown)
