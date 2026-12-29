"""Юзабіліті-сесія: три задачі з таймером, анкета SUS, рядок з результатом.

Нічого нікуди не надсилається: учасник сам копіює рядок і передає його авторові.
"""

import json
import time

import streamlit as st

from eval.sus import STATEMENTS

REPORT = (
    "Забронював номер 5, у списку «Замовлені номери» натиснув «Оплатити» двічі, бо сторінка "
    "довго думала. Обидва рази показало, що оплата успішна. Тепер у платежах два записи по 120 "
    "за одне бронювання, а мав бути один."
)
TASKS = [
    (
        "UC1",
        "Дізнайтеся з бази знань, яку severity отримує подвійний платіж, "
        "і знайдіть назву нотатки, звідки взято відповідь.",
        None,
    ),
    ("UC2", "Підготуйте баг-репорт із цього листа гостя:", REPORT),
    ("UC4", "Збережіть підготовлений баг-репорт у базу знань.", None),
]


def performed(task: str, service, since: int) -> bool:
    """Чи виконано дію насправді: за журналом, а не зі слів учасника."""
    rows = service.history.list()
    if task == "UC4":
        return any(r["saved_path"] for r in rows)
    kind = {"UC1": "ask", "UC2": "team"}[task]
    return any(r["kind"] == kind for r in rows[: len(rows) - since])


def usability_panel(service) -> None:
    s = st.session_state.setdefault("usability", {"step": -1, "tasks": {}})
    with st.container(border=True):
        step = s["step"]
        if step == -1:
            st.markdown(
                "**Допоможіть оцінити зручність.** Три короткі задачі й анкета, до 10 хвилин. "
                "Перевіряємо застосунок, а не вас. Імен і контактів не збираємо."
            )
            if st.button("Почати"):
                s["step"] = 0
                st.rerun()
        elif step < len(TASKS):
            _task(s, service, *TASKS[step])
        elif step == len(TASKS):
            _survey(s)
        else:
            st.success("Дякуємо! Скопіюйте рядок і надішліть його тому, хто вас запросив.")
            st.code(json.dumps(s["result"], ensure_ascii=False), language=None, wrap_lines=True)


def _task(s: dict, service, task: str, text: str, material: str | None) -> None:
    st.markdown(f"**Задача {s['step'] + 1} з {len(TASKS)}.** {text}")
    if material:
        st.code(material, language=None, wrap_lines=True)
    if "started" not in s:
        if st.button("Почати задачу"):
            s["started"], s["rows"] = time.time(), len(service.history.list())
            st.rerun()
        return
    st.caption("Час іде. Виконайте задачу нижче, потім поверніться сюди.")
    done, failed, _ = st.columns([1, 1, 3])
    finished = done.button("Виконано", type="primary")
    if finished or failed.button("Не вийшло"):
        s["tasks"][task] = {
            "seconds": round(time.time() - s.pop("started")),
            "said_done": finished,
            "done": performed(task, service, s.pop("rows")),
        }
        s["step"] += 1
        st.rerun()


def _survey(s: dict) -> None:
    st.markdown("**Анкета.** 1 – зовсім не згоден, 5 – повністю згоден.")
    with st.form("sus"):
        answers = [
            st.radio(f"{i}. {q}", range(1, 6), index=None, horizontal=True, key=f"sus_{i}")
            for i, q in enumerate(STATEMENTS, 1)
        ]
        manual = st.number_input(
            "Скільки хвилин ви писали б такий баг-репорт вручну?", 0, 240, value=None
        )
        comment = st.text_area("Де ви помилилися, шукали потрібне або просили допомоги?", height=80)
        if st.form_submit_button("Завершити"):
            if None in answers:
                st.warning("Дайте відповідь на всі 10 тверджень.")
                return
            s["result"] = {
                "tasks": s["tasks"],
                "sus": answers,
                "manual_min": manual,
                "comment": comment.strip(),
            }
            s["step"] += 1
            st.rerun()
