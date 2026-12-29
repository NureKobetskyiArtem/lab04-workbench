"""Сервісний шар: усі сценарії робочого місця без залежності від інтерфейсу."""

import logging
import re
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from app.nodes import DEFECT_ID, mask_personal_data, triage_issues
from kb.vault import iter_notes

from .exporters import next_bug_id, save_to_vault, to_markdown, to_tracker_json, to_vault_note
from .runner import OnEvent, RunResult, run_agent
from .storage import HistoryStore

SOURCE = re.compile(r'source="\[\[([^\]]+)\]\]" path="([^"]+)"')
CONTEXT_SOURCE = re.compile(r'<fragment source="\[\[([^#\]]+)')
CITATION = re.compile(r"\[\[([^\]]+)\]\]")


def note_name(citation: str) -> str:
    """«Дефекти/BR-05 Дати.md#Симптом» -> «BR-05 Дати»: модель інколи дописує папку."""
    return citation.split("#")[0].split("/")[-1].removesuffix(".md").strip()


@dataclass
class Answer:
    run_id: str
    text: str
    sources: list[dict]  # [{"label": "Шкала severity#S3", "path": "...", "url": "obsidian://..."}]
    invalid_citations: list[str]
    result: RunResult

    @property
    def linked_text(self) -> str:
        """[[Нотатка#Розділ]] -> посилання, що відкриває нотатку в Obsidian."""
        urls = {s["label"]: s["url"] for s in self.sources}
        notes = {s["label"].split("#")[0]: s["url"] for s in self.sources}

        def link(match: re.Match) -> str:
            url = urls.get(match[1]) or notes.get(note_name(match[1]))
            return f"[{match[1]}]({url})" if url else match[0]

        return CITATION.sub(link, self.text)


@dataclass
class TeamRun:
    run_id: str
    report: str
    result: RunResult

    @property
    def state(self) -> dict:
        return self.result.state

    @property
    def is_bug(self) -> bool:
        """Картку можна передати далі. Запитання до автора і відмова не є баг-репортом."""
        return bool(self.state.get("triage")) and self.state.get("stop_reason") not in (
            None,
            "needs_info",
            "rejected",
        )

    @property
    def similar_defects(self) -> list[str]:
        """Відомі дефекти, які знайшов пошук. Чи це справді повтор, вирішує людина."""
        found = CONTEXT_SOURCE.findall(self.state.get("kb_context", ""))
        return [note for note in dict.fromkeys(found) if DEFECT_ID.match(note)]

    def corrected(self, severity: str, priority: str) -> dict:
        """Стан з оцінкою людини. Рішення агентів у журналі не змінюється."""
        state = deepcopy(self.state)
        state["triage"] |= {"severity": severity, "priority": priority}
        return state


class WorkbenchService:
    def __init__(
        self,
        team_agent,
        kb_agent,
        history: HistoryStore,
        vault: Path,
        vault_name: str = "",
        reindex: Callable[[], object] | None = None,
    ):
        self.team_agent, self.kb_agent, self.history = team_agent, kb_agent, history
        self.vault, self.vault_name, self.reindex = vault, vault_name, reindex

    # UC1 -----------------------------------------------------------------
    def ask(self, question: str, on_event: OnEvent | None = None) -> Answer:
        result = run_agent(self.kb_agent, question, on_event)
        # Джерела беремо з результатів пошуку: модель може назвати нотатку, якої не бачила
        found = dict(pair for output in result.tool_outputs for pair in SOURCE.findall(output))
        notes = {label.split("#")[0] for label in found}
        invalid = sorted(
            {c for c in CITATION.findall(result.final_text) if note_name(c) not in notes}
        )
        sources = [
            {"label": label, "path": path, "url": self.obsidian_url(path)}
            for label, path in found.items()
        ]
        text = result.final_text
        if result.call_limit:
            text = "Агент не встиг відповісти за дозволену кількість кроків. Уточніть питання."
        run_id = self.history.add(
            "ask",
            mask_personal_data(question),
            text,
            sum(result.llm_calls.values()),
            result.tokens,
            result.seconds,
            "call_limit" if result.call_limit else "answered",
            {"sources": list(found), "invalid": invalid},
        )
        return Answer(run_id, text, sources, invalid, result)

    def obsidian_url(self, path: str) -> str:
        name = quote(self.vault_name, safe="")
        return f"obsidian://open?vault={name}&file={quote(path, safe='')}"

    def link_notes(self, text: str) -> str:
        """[[Нотатка#Розділ]] у звіті -> посилання на наявну нотатку сховища."""
        paths = {n.title: n.path for n in iter_notes(self.vault)}

        def link(match: re.Match) -> str:
            path = paths.get(note_name(match[1]))
            return f"[{match[1]}]({self.obsidian_url(path)})" if path else match[0]

        return CITATION.sub(link, text)

    # UC2 -----------------------------------------------------------------
    def run_team(self, request: str, on_event: OnEvent | None = None) -> TeamRun:
        result = run_agent(self.team_agent, request, on_event)
        state = result.state
        if result.call_limit:
            state["stop_reason"] = "needs_info"
        report = state.get("report") or result.final_text
        triage = state.get("triage") or {}
        run_id = self.history.add(
            "team",
            mask_personal_data(state.get("request") or request),
            report,
            sum(result.llm_calls.values()),
            result.tokens,
            result.seconds,
            state.get("stop_reason", ""),
            {
                "drafts": state.get("drafts"),
                "severity": triage.get("severity"),
                "priority": triage.get("priority"),
                "knowledge": triage.get("knowledge", []),
                "duplicate_of": triage.get("duplicate_of", ""),
            },
        )
        return TeamRun(run_id, report, result)

    # UC3 -----------------------------------------------------------------
    def export_bug(self, run: TeamRun, severity: str, priority: str) -> dict[str, str]:
        self._check(run, severity, priority)
        state = run.corrected(severity, priority)
        return {"md": to_markdown(state), "json": to_tracker_json(state)}

    # UC4 -----------------------------------------------------------------
    def save_bug(
        self, run: TeamRun, reviewer: str, confirmed: bool, severity: str, priority: str
    ) -> Path:
        """Записує картку в Inbox лише після підтвердження людиною, один раз на запуск."""
        if not confirmed:
            raise PermissionError("Підтвердьте, що картку перевірено")
        if not reviewer.strip():
            raise ValueError("Вкажіть ім'я того, хто перевірив картку")
        self._check(run, severity, priority)
        if self.saved_path(run.run_id):
            raise ValueError("Картку вже збережено")
        state = run.corrected(severity, priority)
        bug_id = next_bug_id(self.vault)
        note = to_vault_note(state, bug_id, run.run_id, reviewer.strip())
        path = save_to_vault(self.vault, note, f"{bug_id} {state['bug']['title']}")
        before = run.state["triage"]
        changed = (severity, priority) != (before.get("severity"), before.get("priority"))
        self.history.mark_saved(
            run.run_id,
            path.relative_to(self.vault.resolve()).as_posix(),
            {"reviewer": reviewer.strip(), "corrected": changed, "final": f"{severity} {priority}"},
        )
        if self.reindex:
            try:
                self.reindex()
            except Exception:  # картку вже збережено, індекс можна оновити пізніше
                logging.exception("reindex failed")
        return path

    def saved_path(self, run_id: str) -> str | None:
        return (self.history.get(run_id) or {}).get("saved_path")

    @staticmethod
    def _check(run: TeamRun, severity: str, priority: str) -> None:
        if not run.is_bug:
            raise ValueError("Результат запуску не є баг-репортом")
        issues = triage_issues({"severity": severity, "priority": priority})
        if issues:
            raise ValueError(" ".join(issues))

    # UC5 -----------------------------------------------------------------
    def rate(self, run_id: str, positive: bool) -> None:
        self.history.rate(run_id, int(positive))

    # UC6 -----------------------------------------------------------------
    def open_bugs(self, priorities: list[str] | None = None) -> list[dict]:
        """Відкриті дефекти з властивостей нотаток, від найважливіших."""
        bugs = [
            {
                "id": n.properties["bug_id"],
                "priority": n.properties.get("priority", ""),
                "severity": n.properties.get("severity", ""),
                "title": n.title.removeprefix(n.properties["bug_id"]).strip(),
                "component": n.properties.get("component", ""),
                "url": self.obsidian_url(n.path),
            }
            for n in iter_notes(self.vault)
            if n.properties.get("bug_id") and n.properties.get("status") == "open"
        ]
        if priorities:
            bugs = [b for b in bugs if b["priority"] in priorities]
        return sorted(bugs, key=lambda b: (b["priority"], b["severity"], b["id"]))


def build_service() -> WorkbenchService:
    """Робоча конфігурація з .env: Ollama, Chroma, сховище Obsidian, SQLite."""
    import os

    from app.agent import build_model, build_workflow
    from app.kb_assistant import build_kb_assistant
    from kb.indexer import index_vault
    from kb.tools import build_tools

    from .context import build_context_search

    tools = build_tools()
    if tools.store.count() == 0:
        raise RuntimeError("Індекс бази знань порожній")
    return WorkbenchService(
        team_agent=build_workflow(build_model(), kb_search=build_context_search(tools)),
        kb_agent=build_kb_assistant(build_model(), tools),
        history=HistoryStore(os.getenv("WORKBENCH_DB", "workbench.db")),
        vault=tools.vault,
        vault_name=os.getenv("OBSIDIAN_VAULT_NAME", tools.vault.name),
        reindex=lambda: index_vault(tools.vault, tools.store),
    )
