"""Команда тріажу з ЛР 3 і вузол контексту з бази знань ЛР 2."""

import os
from collections.abc import Callable

from google.adk import Context, Workflow
from google.adk.models.base_llm import BaseLlm
from google.adk.workflow import JoinNode

from .agents import build_agents
from .nodes import card_check, gate, intake, publish, reject

KbSearch = Callable[[str], str]


def build_model(temperature: float = 0) -> BaseLlm:
    """Локальна модель в Ollama. Імпорт усередині: тестам і демо LiteLLM не потрібен."""
    from google.adk.models.lite_llm import LiteLlm

    return LiteLlm(
        model=f"ollama_chat/{os.getenv('OLLAMA_MODEL', 'qwen3.5:4b')}",
        temperature=temperature,
        num_ctx=4096,
        think=False,
        num_retries=2,
    )


def build_workflow(model: BaseLlm | str, kb_search: KbSearch | None = None) -> Workflow:
    a = build_agents(model)
    assessments = JoinNode(name="assessments")  # чекає на обидві паралельні гілки

    def retrieve_context(ctx: Context, node_input):
        """Детермінований пошук: правила тріажу і схожі дефекти для керівника."""
        request = ctx.state.get("request", "")
        ctx.state["kb_context"] = kb_search(request) if kb_search else "NOT_FOUND"
        return node_input

    return Workflow(
        name="triage_team",
        max_concurrency=2,
        edges=[
            ("START", intake),
            (intake, {"ok": retrieve_context, "reject": reject}),
            (retrieve_context, a["reproducer"], card_check),
            (
                card_check,
                {
                    "ok": (a["classifier"], a["impact"]),
                    "fix": a["reproducer"],
                    "needs_info": publish,
                },
            ),
            (a["classifier"], assessments),
            (a["impact"], assessments),
            (assessments, a["lead"], gate),
            (
                gate,
                {
                    "revise": a["reproducer"],
                    "recheck": a["lead"],
                    "needs_info": publish,
                    "publish": publish,
                },
            ),
        ],
    )
