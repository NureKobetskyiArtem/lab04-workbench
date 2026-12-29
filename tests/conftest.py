"""Фікстури: копія тестового сховища і сервіс із підмінними моделями."""

import shutil
from pathlib import Path

import chromadb
import pytest

from app.agent import build_workflow
from app.kb_assistant import build_kb_assistant
from kb.embedder import HashEmbedder
from kb.indexer import index_vault
from kb.store import KnowledgeStore
from kb.tools import KnowledgeTools
from tests.fixtures import script
from tests.scripted import ScriptedLlm, ToolCallingLlm
from workbench.context import build_context_search
from workbench.service import WorkbenchService
from workbench.storage import HistoryStore


@pytest.fixture
def vault(tmp_path) -> Path:
    target = tmp_path / "vault"
    shutil.copytree(Path(__file__).parent / "vault", target)
    return target


@pytest.fixture
def kb_tools(vault, tmp_path) -> KnowledgeTools:
    client = chromadb.PersistentClient(path=str(tmp_path / "chroma"))
    store = KnowledgeStore(HashEmbedder(), "test_kb", client=client)
    index_vault(vault, store)
    return KnowledgeTools(store, vault, top_k=3, max_distance=0.9)


@pytest.fixture
def make_service(kb_tools, vault, tmp_path):
    """Сервіс із довільним сценарієм команди та відповіддю асистента."""

    def make(replies: dict | None = None, answer: str | None = None) -> WorkbenchService:
        team = ScriptedLlm(model="scripted", script=replies or script())
        kb = ToolCallingLlm(
            model="scripted",
            calls=[("search_knowledge", {"query": "подвійний платіж гроші оплата"})],
            answer=answer or "Подвійний платіж має S2 і P1 [[Правила тріажу#Гроші та оплата]].",
        )
        service = WorkbenchService(
            team_agent=build_workflow(team, kb_search=build_context_search(kb_tools)),
            kb_agent=build_kb_assistant(kb, kb_tools),
            history=HistoryStore(tmp_path / "history.db"),
            vault=vault,
            vault_name="kb-vault",
            reindex=lambda: index_vault(vault, kb_tools.store),
        )
        service.team_model = team
        return service

    return make


@pytest.fixture
def service(make_service) -> WorkbenchService:
    return make_service()
