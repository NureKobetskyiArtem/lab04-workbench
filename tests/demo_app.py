"""Демонстраційний режим без моделі та юзабіліті-сесія.

uv run streamlit run tests/demo_app.py
"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # Streamlit додає до шляхів лише каталог tests

import chromadb  # noqa: E402
import streamlit as st  # noqa: E402

from app.agent import build_workflow  # noqa: E402
from app.kb_assistant import build_kb_assistant  # noqa: E402
from kb.embedder import HashEmbedder  # noqa: E402
from kb.indexer import index_vault  # noqa: E402
from kb.store import KnowledgeStore  # noqa: E402
from kb.tools import KnowledgeTools  # noqa: E402
from tests.demo_models import RECORDED, ExtractiveKb, ReplayTeam  # noqa: E402
from tests.usability import usability_panel  # noqa: E402
from workbench.context import build_context_search  # noqa: E402
from workbench.service import WorkbenchService  # noqa: E402
from workbench.storage import HistoryStore  # noqa: E402


def demo_service(delay: float = 0.7) -> WorkbenchService:
    tmp = Path(tempfile.mkdtemp(prefix="workbench-demo-"))
    vault = tmp / "kb-vault"
    shutil.copytree(ROOT / "tests" / "vault", vault)
    store = KnowledgeStore(
        HashEmbedder(), "demo_kb", client=chromadb.PersistentClient(path=str(tmp / "chroma"))
    )
    index_vault(vault, store)
    tools = KnowledgeTools(store, vault, top_k=3, max_distance=0.85)
    records = json.loads(RECORDED.read_text(encoding="utf-8"))
    return WorkbenchService(
        team_agent=build_workflow(
            ReplayTeam(model="demo", records=records, delay=delay),
            kb_search=build_context_search(tools),
        ),
        kb_agent=build_kb_assistant(ExtractiveKb(model="demo", delay=delay), tools),
        history=HistoryStore(tmp / "history.db"),
        vault=vault,
        vault_name="kb-vault",
        reindex=lambda: index_vault(vault, store),
    )


# Окремий сервіс на сесію: учасники не бачать карток один одного
if "service" not in st.session_state:
    st.session_state["service"] = demo_service()
st.caption(
    "Демонстраційний режим: відповіді моделі записано заздалегідь, дані зникнуть після сесії."
)
usability_panel(st.session_state["service"])
exec(compile((ROOT / "streamlit_app.py").read_text(encoding="utf-8"), "streamlit_app.py", "exec"))
