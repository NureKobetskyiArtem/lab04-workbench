"""Робоче місце інженера підтримки: база знань, команда тріажу, відкриті дефекти.

Запуск: uv run streamlit run streamlit_app.py
"""

import re

import pandas as pd
import streamlit as st

from app.schemas import PRIORITIES, SEVERITIES
from workbench.service import WorkbenchService, build_service

MAX_TEAM_RUNS = 10  # запусків команди за сесію
MAX_QUESTIONS = 30
MAX_CHARS = 2000
NODE_LABELS = {
    "intake": "Перевірка звернення",
    "retrieve_context": "Пошук правил і схожих дефектів у базі знань",
    "reproducer": "Тестувальник описав кроки відтворення",
    "card_check": "Перевірка картки",
    "classifier": "Класифікатор визначив severity",
    "impact_analyst": "Аналітик оцінив вплив",
    "assessments": "Обидві оцінки зібрано",
    "triage_lead": "Керівник тріажу ухвалив рішення",
    "gate": "Перевірка рішення",
    "publish": "Звіт готовий",
    "reject": "Звернення відхилено",
}
ROUTES = {
    "ok": "добре",
    "fix": "на виправлення",
    "revise": "на доопрацювання",
    "recheck": "рішення недопустиме, повернуто керівникові",
    "needs_info": "потрібні уточнення від автора",
    "publish": "прийнято",
    "reject": "відхилено",
}

st.set_page_config(page_title="Робоче місце інженера підтримки", page_icon="🛎️", layout="wide")


@st.cache_resource(show_spinner="Відкриваю базу знань…")
def cached_service() -> WorkbenchService:
    return build_service()


def get_service() -> WorkbenchService | None:
    if "service" in st.session_state:  # тести і демо підставляють свій сервіс
        return st.session_state["service"]
    try:
        return cached_service()
    except Exception as exc:  # немає сховища, індексу або Ollama
        st.error(f"Не вдалося запустити сервіс: {exc}")
        st.info(
            "Перевірте .env (OBSIDIAN_VAULT, CHROMA_PATH), запустіть Ollama "
            "і виконайте індексацію: uv run python -m kb.indexer"
        )
        return None


def rating(run_id: str, key: str) -> None:
    """Оцінку записуємо лише тоді, коли користувач її змінив, а не на кожному перезапуску."""

    def save() -> None:
        if (value := st.session_state[key]) is not None:
            service.rate(run_id, positive=bool(value))

    st.feedback("thumbs", key=key, on_change=save)


service = get_service()
if service is None:
    st.stop()
state = st.session_state
state.setdefault("messages", [])
state.setdefault("questions", 0)
state.setdefault("team_runs", 0)

tab_ask, tab_team, tab_history = st.tabs(
    ["Питання до бази знань", "Тріаж звернення", "Історія і метрики"]
)

# ------------------------------------------------------------------ База знань
with tab_ask:
    if not state.messages:
        st.caption(
            "Запитайте про правила тріажу, відомі дефекти готелю або REST API. "
            "Наприклад: «Коли дефект отримує S2?»"
        )
    for message in state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if message.get("run_id"):
                rating(message["run_id"], f"rate_{message['run_id']}")
    question = st.chat_input(
        "Ваше питання", max_chars=MAX_CHARS, disabled=state.questions >= MAX_QUESTIONS
    )
    if question and question.strip():
        state.questions += 1
        state.messages.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)
        with st.status("Агент шукає в базі знань…", expanded=True) as status:

            def log(event: dict) -> None:
                for call in event["tools"]:
                    status.write(f"Пошук: {call}")

            try:
                answer = service.ask(question.strip(), on_event=log)
            except Exception as exc:
                status.update(label="Помилка", state="error")
                st.error(f"Модель не відповіла: {type(exc).__name__}. Питання можна повторити.")
                state.messages.pop()
                st.stop()
            status.update(label="Відповідь готова", state="complete")
        content = answer.linked_text
        if answer.sources:
            content += "\n\n**Знайдені фрагменти (відкриються в Obsidian):**\n" + "\n".join(
                f"- [{s['label']}]({s['url']})" for s in answer.sources
            )
        if answer.invalid_citations:
            content += "\n\n:warning: Посилання без підтвердження: " + ", ".join(
                answer.invalid_citations
            )
        state.messages.append({"role": "assistant", "content": content, "run_id": answer.run_id})
        st.rerun()

# ------------------------------------------------------------------ Команда агентів
with tab_team:
    with st.form("team_form"):
        request = st.text_area(
            "Текст звернення",
            height=120,
            max_chars=MAX_CHARS,
            placeholder="Вставте лист або повідомлення гостя без змін.",
            help="Пошта й телефон приховуються до передачі моделі.",
        )
        submitted = st.form_submit_button(
            "Запустити тріаж", type="primary", disabled=state.team_runs >= MAX_TEAM_RUNS
        )
    if submitted and not request.strip():
        st.warning("Вставте текст звернення.")
    elif submitted:
        state.team_runs += 1
        state.pop("last_run", None)
        with st.status("Команда працює…", expanded=True) as status:

            def show(event: dict) -> None:
                if event["node"] in NODE_LABELS:
                    route = (
                        f" → {ROUTES.get(event['route'], event['route'])}" if event["route"] else ""
                    )
                    status.write(f"{event['t']:.0f} с · {NODE_LABELS[event['node']]}{route}")

            try:
                state.last_run = service.run_team(request.strip(), on_event=show)
                status.update(label="Готово", state="complete", expanded=False)
            except Exception as exc:
                status.update(label="Помилка", state="error")
                st.error(f"Команда не завершила роботу: {type(exc).__name__}. Запустіть ще раз.")

    run = state.get("last_run")
    if run:
        cols = st.columns(4)
        cols[0].metric("Карток", run.state.get("drafts", 0))
        cols[1].metric("Викликів LLM", sum(run.result.llm_calls.values()))
        cols[2].metric("Токенів", run.result.tokens)
        cols[3].metric("Час, с", round(run.result.seconds))
        triage = run.state.get("triage") or {}
        if run.is_bug and run.similar_defects:
            links = service.link_notes(", ".join(f"[[{d}]]" for d in run.similar_defects))
            st.info(f"Перевірте, чи це не повтор відомого дефекту: {links}")
        with st.container(border=True):
            # Заголовки звіту на два рівні менші, щоб він не затуляв сторінку
            st.markdown(re.sub(r"^#", "###", service.link_notes(run.report), flags=re.M))
        rating(run.run_id, f"rate_{run.run_id}")

        if run.is_bug:
            st.subheader("Перевірка людиною")
            saved = service.saved_path(run.run_id)
            st.caption("Агенти можуть помилитися в оцінці. Виправте її тут, якщо потрібно.")
            c1, c2 = st.columns(2)
            pick = {"disabled": bool(saved)}
            severity = c1.selectbox(
                "Severity",
                SEVERITIES,
                index=SEVERITIES.index(triage["severity"])
                if triage["severity"] in SEVERITIES
                else 2,
                key=f"severity_{run.run_id}",
                **pick,
            )
            priority = c2.selectbox(
                "Priority",
                PRIORITIES,
                index=PRIORITIES.index(triage["priority"])
                if triage["priority"] in PRIORITIES
                else 1,
                key=f"priority_{run.run_id}",
                **pick,
            )
            try:
                files = service.export_bug(run, severity, priority)
            except ValueError as exc:
                files = None
                st.error(str(exc))
            if files:
                c1.download_button("Завантажити .md", files["md"], file_name="bug.md")
                c2.download_button(
                    "Завантажити .json для трекера", files["json"], file_name="bug.json"
                )
            if saved:
                st.success(f"Збережено в базу знань: {saved}")
            else:
                reviewer = st.text_input("Ваше ім'я", key="reviewer", max_chars=60)
                confirmed = st.checkbox(
                    "Я перевірив кроки, severity і priority", key=f"confirm_{run.run_id}"
                )
                ready = bool(files and confirmed and reviewer.strip())
                if st.button("Зберегти в базу знань", disabled=not ready):
                    service.save_bug(run, reviewer, confirmed, severity, priority)
                    st.rerun()
                if not ready:
                    st.caption("Щоб зберегти, вкажіть ім'я і підтвердьте перевірку.")

    st.subheader("Відкриті дефекти")
    chosen = st.pills("Пріоритет", PRIORITIES, selection_mode="multi", default=PRIORITIES)
    bugs = service.open_bugs(list(chosen)) if chosen else []
    if bugs:
        st.dataframe(
            pd.DataFrame(bugs),
            hide_index=True,
            column_config={
                "id": "№",
                "priority": "Priority",
                "severity": "Severity",
                "title": st.column_config.TextColumn("Дефект", width="large"),
                "component": "Компонент",
                "url": st.column_config.LinkColumn("Нотатка", display_text="відкрити"),
            },
        )
    else:
        st.caption("Немає дефектів з обраним пріоритетом.")

# ------------------------------------------------------------------ Історія
with tab_history:
    summary = service.history.summary()
    cols = st.columns(5)
    cols[0].metric("Запусків", summary["runs"])
    cols[1].metric("Сер. викликів LLM", round(summary["avg_calls"] or 0, 1))
    cols[2].metric("Сер. час, с", round(summary["avg_seconds"] or 0, 1))
    share = summary["positive_share"]
    cols[3].metric("Позитивних оцінок", "—" if share is None else f"{share:.0%}")
    cols[4].metric("Збережено карток", summary["saved"])
    rows = service.history.list()
    if rows:
        frame = pd.DataFrame(rows).assign(created=lambda f: pd.to_datetime(f["created"]))
        st.dataframe(
            frame,
            hide_index=True,
            column_order=[
                "created",
                "kind",
                "input",
                "llm_calls",
                "tokens",
                "seconds",
                "stop_reason",
                "rating",
                "saved_path",
            ],
            column_config={
                "created": st.column_config.DatetimeColumn("Час", format="DD.MM HH:mm"),
                "kind": st.column_config.TextColumn("Тип", width="small"),
                "input": st.column_config.TextColumn("Запит", width="medium"),
                "llm_calls": "LLM",
                "tokens": "Токени",
                "seconds": st.column_config.NumberColumn("Час, с", format="%.0f"),
                "stop_reason": "Результат",
                "rating": "Оцінка",
                "saved_path": "Збережено",
            },
        )
        st.download_button("Експорт CSV", frame.to_csv(index=False), file_name="runs.csv")
    else:
        st.caption("Запусків ще немає.")

# Бічну панель малюємо останньою: лічильник уже враховує поточний запуск
with st.sidebar:
    st.header("Інженер підтримки")
    st.caption("Етап ЖЦ ПЗ: супровід")
    st.metric("Запусків тріажу в сесії", f"{state.team_runs} / {MAX_TEAM_RUNS}")
    st.metric("Питань у сесії", f"{state.questions} / {MAX_QUESTIONS}")
    st.caption(f"Сховище Obsidian: {service.vault_name or 'не налаштовано'}")
