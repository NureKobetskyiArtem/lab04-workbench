"""Детерміновані вузли графа: перевірки, маршрутизація і звіт без LLM."""

import re

from google.adk import Context, Event

from .schemas import PRIORITIES, SEVERITIES

MAX_DRAFTS = 3  # скільки разів reproducer може написати картку
MAX_LEAD_FIXES = 1  # скільки разів керівник може виправити недопустиме рішення
MIN_REQUEST_CHARS = 15
MAX_REQUEST_CHARS = 2000

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE = re.compile(r"\+?\d[\d\s()-]{8,}\d")
# Адреси сторінок і числа від двох цифр: саме їх модель найчастіше вигадує
FACT = re.compile(r"/[A-Za-z_][\w/]*|\d{2,}")
SOURCE = re.compile(r'<fragment source="\[\[([^\]]+)\]\]"')
SCORE = re.compile(r"severity|priority|пріоритет|класифікац|\b[SP][1-5]\b", re.IGNORECASE)
DEFECT_ID = re.compile(r"(?:BR|WB)-\d+")


def as_text(node_input) -> str:
    """Перше повідомлення графа надходить як types.Content, а не рядок."""
    if hasattr(node_input, "parts"):
        return "".join(p.text or "" for p in node_input.parts or [])
    return str(node_input or "")


def mask_personal_data(text: str) -> str:
    """Контакти гостей не потрібні для тріажу, тому модель їх не отримує."""
    return PHONE.sub("[телефон]", EMAIL.sub("[пошта]", text))


def intake(ctx: Context, node_input) -> Event:
    """Перевіряє звернення, прибирає контакти і готує стан."""
    text = as_text(node_input).strip()
    ctx.state["drafts"] = 0
    ctx.state["lead_fixes"] = 0
    ctx.state["feedback"] = ""
    ctx.state["lead_feedback"] = ""
    ctx.state["open_issues"] = []
    if len(text) < MIN_REQUEST_CHARS:
        return Event(route="reject", output="опишіть проблему щонайменше одним реченням.")
    if len(text) > MAX_REQUEST_CHARS:
        return Event(route="reject", output=f"текст довший за {MAX_REQUEST_CHARS} символів.")
    text = mask_personal_data(text)
    ctx.state["request"] = text
    return Event(route="ok", output=text)


def card_issues(bug: dict, request: str = "") -> list[str]:
    """Формальні вимоги до картки, які перевіряє код, а не модель."""
    issues = []
    steps = [s for s in bug.get("steps") or [] if str(s).strip()]
    if not 2 <= len(steps) <= 8:
        issues.append(f"Потрібно 2-8 кроків відтворення, отримано {len(steps)}.")
    for field in ("title", "expected", "actual"):
        if not str(bug.get(field, "")).strip():
            issues.append(f"Порожнє поле {field}.")
    expected, actual = (str(bug.get(k, "")).strip().lower() for k in ("expected", "actual"))
    if expected and expected == actual:
        issues.append("Очікуваний і фактичний результат збігаються.")
    if request:
        text = " ".join([*steps, str(bug.get("actual", ""))])
        invented = sorted(set(FACT.findall(text)) - set(FACT.findall(request)))
        if invented:
            issues.append("Цих даних немає у зверненні: " + ", ".join(invented) + ".")
    return issues


def triage_issues(triage: dict) -> list[str]:
    """Severity і priority мають бути з дозволених множин і не суперечити одне одному."""
    severity, priority = triage.get("severity"), triage.get("priority")
    issues = []
    if severity not in SEVERITIES:
        issues.append(f"severity має бути одним із {', '.join(SEVERITIES)}, отримано {severity!r}.")
    if priority not in PRIORITIES:
        issues.append(f"priority має бути одним із {', '.join(PRIORITIES)}, отримано {priority!r}.")
    if severity in ("S1", "S2") and priority == "P3":
        issues.append(f"{severity} не може мати пріоритет P3.")
    if severity == "S5" and priority == "P1":
        issues.append("S5 не може мати пріоритет P1.")
    return issues


def card_check(ctx: Context, node_input) -> Event:
    """Після reproducer: погана картка повертається до виклику трьох інших агентів."""
    ctx.state["drafts"] = ctx.state.get("drafts", 0) + 1
    bug = node_input or {}
    if not bug.get("steps") and bug.get("missing_info"):
        ctx.state["stop_reason"] = "needs_info"
        return Event(route="needs_info", output=bug)
    issues = card_issues(bug, ctx.state.get("request", ""))
    if issues and ctx.state["drafts"] < MAX_DRAFTS:
        ctx.state["feedback"] = "Виправ картку: " + " ".join(issues)
        return Event(route="fix", output=issues)
    ctx.state["open_issues"] = issues  # на останній спробі лише фіксуємо
    return Event(route="ok", output=bug)


def verified_knowledge(triage: dict, context: str) -> dict:
    """Залишає лише посилання та номери дефектів, які справді були в контексті."""
    sources = SOURCE.findall(context)
    cited = {c.strip("[] ") for c in triage.get("knowledge") or []}
    known = {m[0] for m in (DEFECT_ID.match(s) for s in sources) if m}
    duplicate = DEFECT_ID.search(triage.get("duplicate_of") or "")
    return {
        **triage,
        "knowledge": [s for s in dict.fromkeys(sources) if s in cited],
        "duplicate_of": duplicate[0] if duplicate and duplicate[0] in known else "",
    }


def gate(ctx: Context, node_input) -> Event:
    """Рішення керівника + допустимі значення + ліміти -> куди йти далі."""
    triage = verified_knowledge(node_input or {}, ctx.state.get("kb_context", ""))
    if triage.get("decision") == "REVISE" and any(map(SCORE.search, triage.get("comments") or [])):
        # Зауваження до оцінки reproducer виконати не може, а керівник уже поставив власну
        triage |= {"decision": "APPROVE", "comments": []}
    ctx.state["triage"] = triage
    if triage.get("decision") == "ASK_REPORTER":
        # Відповідь знає лише автор: повертати картку агентові немає сенсу
        ctx.state["stop_reason"] = "needs_info"
        return Event(route="needs_info", output=triage)
    issues = triage_issues(triage)
    if issues and ctx.state.get("lead_fixes", 0) < MAX_LEAD_FIXES:
        ctx.state["lead_fixes"] = ctx.state.get("lead_fixes", 0) + 1
        ctx.state["lead_feedback"] = " ".join(issues)
        return Event(route="recheck", output=triage)
    ctx.state["lead_feedback"] = ""
    if issues:
        ctx.state["open_issues"] = [*ctx.state.get("open_issues", []), *issues]
        ctx.state["stop_reason"] = "invalid_triage"
        return Event(route="publish", output=triage)
    if triage.get("decision") == "APPROVE":
        ctx.state["stop_reason"] = "approved"
        return Event(route="publish", output=triage)
    if ctx.state.get("drafts", 0) >= MAX_DRAFTS:
        ctx.state["stop_reason"] = "max_drafts"
        return Event(route="publish", output=triage)
    ctx.state["lead_fixes"] = 0
    ctx.state["feedback"] = "; ".join(triage.get("comments", []))
    return Event(route="revise", output=triage)


def render_report(state: dict) -> str:
    """Збирає підсумкову картку дефекту зі стану сесії."""
    bug = state.get("bug") or {}
    cls = state.get("classification") or {}
    imp = state.get("impact") or {}
    tri = state.get("triage") or {}
    stop = state.get("stop_reason", "?")
    lines = [f"# {bug.get('title', 'Дефект')}", ""]
    if stop == "needs_info":
        lines += [
            "Тріаж не виконано: у зверненні бракує даних.",
            "",
            "## Запитання до автора",
            *[f"- {q}" for q in tri.get("comments") or bug.get("missing_info", [])],
        ]
        return "\n".join(lines)
    risk = "так" if imp.get("money_or_data_risk") else "ні"
    lines += [
        f"**Severity:** {tri.get('severity', '?')}  **Priority:** {tri.get('priority', '?')}  "
        f"**Компонент:** {cls.get('component', '?')}  **Тип:** {cls.get('bug_type', '?')}",
        "",
        "## Кроки відтворення",
        *[f"{i}. {s}" for i, s in enumerate(bug.get("steps", []), 1)],
        "",
        f"**Очікуваний результат:** {bug.get('expected', '')}",
        "",
        f"**Фактичний результат:** {bug.get('actual', '')}",
        "",
        "## Вплив",
        f"- Кого стосується: {imp.get('affected', '')}",
        f"- Ризик для грошей або даних: {risk}",
        f"- Обхідний шлях: {imp.get('workaround', '')}",
        "",
        "## Обґрунтування",
        tri.get("reason", ""),
    ]
    if tri.get("duplicate_of"):
        lines += ["", f"**Можливий повтор:** {tri['duplicate_of']}"]
    if tri.get("knowledge"):
        lines += ["", "## Правила і відомі дефекти", *[f"- [[{s}]]" for s in tri["knowledge"]]]
    if bug.get("missing_info"):
        lines += ["", "## Уточнити в автора", *[f"- {q}" for q in bug["missing_info"]]]
    lines += [
        "",
        "## Рішення",
        f"{tri.get('decision', '?')}, карток: {state.get('drafts', 0)}, зупинка: {stop}.",
    ]
    if tri.get("decision") == "REVISE" and tri.get("comments"):
        lines += ["", "Невиконані зауваження:", *[f"- {c}" for c in tri["comments"]]]
    if state.get("open_issues"):
        lines += [
            "",
            "Порушення, які не вдалося виправити:",
            *[f"- {i}" for i in state["open_issues"]],
        ]
    return "\n".join(lines)


def publish(ctx: Context, node_input) -> Event:
    report = render_report(ctx.state.to_dict())
    ctx.state["report"] = report
    return Event(message=report, output=report)


def reject(ctx: Context, node_input) -> Event:
    ctx.state["stop_reason"] = "rejected"
    return Event(message=f"Звернення відхилено: {node_input}", output=None)
