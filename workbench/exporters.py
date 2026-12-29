"""Артефакти етапу супроводу: баг-репорт .md і .json, нотатка для сховища."""

import json
import re
from datetime import date
from pathlib import Path

INBOX = "Inbox"
# Назви компонентів у сховищі українські, у схемі агента англійські
COMPONENTS = {
    "booking": "бронювання",
    "payment": "оплата",
    "services": "послуги",
    "access": "доступ",
    "server": "сервер",
    "interface": "інтерфейс",
    "other": "інше",
}
BUG_ID = re.compile(r"^WB-(\d+)")


def bug_body(state: dict) -> str:
    """Текст баг-репорту без внутрішніх подробиць роботи агентів."""
    bug, tri = state.get("bug") or {}, state.get("triage") or {}
    cls, imp = state.get("classification") or {}, state.get("impact") or {}
    lines = [
        "## Кроки відтворення",
        *[f"{i}. {s}" for i, s in enumerate(bug.get("steps", []), 1)],
        "",
        "## Очікуваний результат",
        bug.get("expected", ""),
        "",
        "## Фактичний результат",
        bug.get("actual", ""),
        "",
        "## Оцінка",
        f"- Severity: {tri.get('severity', '?')}",
        f"- Priority: {tri.get('priority', '?')}",
        f"- Компонент: {cls.get('component', '?')}",
        f"- Кого стосується: {imp.get('affected', '')}",
        f"- Обхідний шлях: {imp.get('workaround', '')}",
    ]
    if tri.get("duplicate_of"):
        lines.append(f"- Можливий повтор: {tri['duplicate_of']}")
    if bug.get("missing_info"):
        lines += ["", "## Уточнити в автора", *[f"- {q}" for q in bug["missing_info"]]]
    return "\n".join(lines)


def to_markdown(state: dict) -> str:
    return f"# {(state.get('bug') or {}).get('title', 'Дефект')}\n\n{bug_body(state)}\n"


def to_tracker_json(state: dict) -> str:
    """Тіло запиту «Create an issue» у GitHub REST API: title, body, labels."""
    tri, cls = state.get("triage") or {}, state.get("classification") or {}
    issue = {
        "title": (state.get("bug") or {}).get("title", "Дефект"),
        "body": bug_body(state),
        "labels": [
            "bug",
            f"severity: {tri.get('severity', '?')}",
            f"priority: {tri.get('priority', '?')}",
            f"component: {cls.get('component', '?')}",
        ],
    }
    return json.dumps(issue, ensure_ascii=False, indent=2) + "\n"


def slugify(title: str) -> str:
    """Безпечне ім'я файла: літери, цифри, пробіли, дефіси."""
    cleaned = re.sub(r"[^\w\s-]", "", title).strip()
    return re.sub(r"\s+", " ", cleaned)[:80].strip() or "Дефект"


def next_bug_id(vault: Path) -> str:
    numbers = [int(m[1]) for f in (vault / INBOX).glob("*.md") if (m := BUG_ID.match(f.name))]
    return f"WB-{max(numbers, default=0) + 1:02d}"


def to_vault_note(state: dict, bug_id: str, run_id: str, reviewer: str) -> str:
    """Властивості severity, priority і status читає таблиця відкритих дефектів."""
    tri, cls = state.get("triage") or {}, state.get("classification") or {}
    # json.dumps екранує лапки й переноси: ім'я не може дописати власних властивостей
    text = {
        k: json.dumps(v, ensure_ascii=False)
        for k, v in {"source": f"workbench run {run_id}", "approved_by": reviewer}.items()
    }
    links = "\n".join(f"- [[{s}]]" for s in tri.get("knowledge") or [])
    return (
        f"---\ntags: [дефект, inbox]\nbug_id: {bug_id}\n"
        f"severity: {tri.get('severity')}\npriority: {tri.get('priority')}\nstatus: open\n"
        f"component: {COMPONENTS.get(cls.get('component'), 'інше')}\nsource: {text['source']}\n"
        f"approved_by: {text['approved_by']}\nupdated: {date.today().isoformat()}\n---\n"
        f"{to_markdown(state)}" + (f"\n## Пов'язані нотатки\n{links}\n" if links else "")
    )


def save_to_vault(vault: Path, note_text: str, name: str, folder: str = INBOX) -> Path:
    """Пише нотатку лише всередині сховища і ніколи не перезаписує наявну."""
    target_dir = (vault / folder).resolve()
    if not target_dir.is_relative_to(vault.resolve()):
        raise ValueError("folder outside the vault")
    target_dir.mkdir(parents=True, exist_ok=True)
    base, n = slugify(name), 1
    while True:
        path = target_dir / (f"{base}.md" if n == 1 else f"{base} ({n}).md")
        try:
            with path.open("x", encoding="utf-8") as f:  # "x" не дає перезаписати файл
                f.write(note_text)
            return path
        except FileExistsError:
            n += 1
