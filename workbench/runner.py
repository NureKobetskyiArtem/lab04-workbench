"""Запуск ADK-агента або графа з передачею подій в інтерфейс."""

import asyncio
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field

from google.adk import Workflow
from google.adk.agents.invocation_context import LlmCallsLimitExceededError
from google.adk.agents.run_config import RunConfig
from google.adk.runners import InMemoryRunner
from google.genai import types

OnEvent = Callable[[dict], None]
USER = "engineer"


@dataclass
class RunResult:
    state: dict
    trace: list[dict]
    final_text: str
    tool_outputs: list[str] = field(default_factory=list)
    llm_calls: dict[str, int] = field(default_factory=dict)
    tokens: int = 0
    seconds: float = 0.0
    call_limit: bool = False  # запуск зупинено за лімітом викликів моделі


async def run_agent_async(
    agent, text: str, on_event: OnEvent | None = None, max_llm_calls: int = 20
) -> RunResult:
    app_name = "workbench"
    runner = InMemoryRunner(agent=agent, app_name=app_name)
    session = await runner.session_service.create_session(app_name=app_name, user_id=USER)
    result = RunResult(state={}, trace=[], final_text="")
    calls: dict[str, int] = defaultdict(int)
    started = time.perf_counter()
    message = types.Content(role="user", parts=[types.Part(text=text)])
    try:
        async for event in runner.run_async(
            user_id=USER,
            session_id=session.id,
            new_message=message,
            run_config=RunConfig(max_llm_calls=max_llm_calls),
        ):
            parts = (event.content.parts or []) if event.content else []
            event_text = "".join(p.text or "" for p in parts)
            called = [p.function_call for p in parts if p.function_call]
            for p in parts:
                if p.function_response and p.function_response.response:
                    result.tool_outputs.append(str(p.function_response.response.get("result", "")))
            # Події вузлів-функцій мають автором сам граф, це не виклики моделі
            from_model = (
                (event_text or called)
                and event.author != "user"
                and not (isinstance(agent, Workflow) and event.author == agent.name)
            )
            if event.usage_metadata or from_model:
                calls[event.author] += 1
            if event.usage_metadata:
                result.tokens += event.usage_metadata.total_token_count or 0
            if event_text:
                result.final_text = event_text
            path = (event.node_info.path or "") if event.node_info else ""
            record = {
                "t": round(time.perf_counter() - started, 2),
                "author": event.author,
                "node": path.split("/")[-1].split("@")[0],
                "route": event.actions.route if event.actions else None,
                "text": event_text[:300],
                "tools": [
                    f"{c.name}({', '.join(map(str, (c.args or {}).values()))})" for c in called
                ],
            }
            result.trace.append(record)
            if on_event:
                on_event(record)
    except LlmCallsLimitExceededError:
        result.call_limit = True
    session = await runner.session_service.get_session(
        app_name=app_name, user_id=USER, session_id=session.id
    )
    result.state = dict(session.state) if session else {}
    result.llm_calls = dict(calls)
    result.seconds = round(time.perf_counter() - started, 2)
    return result


def run_agent(agent, text: str, on_event: OnEvent | None = None) -> RunResult:
    """Синхронна обгортка: скрипт Streamlit виконується без циклу подій asyncio."""
    return asyncio.run(run_agent_async(agent, text, on_event))
