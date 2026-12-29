"""Моделі демонстраційного режиму: відтворюють записані відповіді справжньої моделі."""

import asyncio
import json
import re
from collections.abc import AsyncGenerator
from pathlib import Path

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from pydantic import Field

from kb.embedder import HashEmbedder
from tests.fixtures import CLASSIFIER, IMPACT_ANALYST, LEAD, REPRODUCER

RECORDED = Path(__file__).parent / "demo_data.json"
FRAGMENT = re.compile(r'source="(\[\[[^\]]+\]\])"[^>]*>\n(.*?)\n</fragment>', re.S)
UNKNOWN = {
    "title": "Демонстраційний режим",
    "steps": [],
    "expected": "",
    "actual": "",
    "missing_info": [
        "Це демонстрація без моделі: вона знає лише звернення з прикладів. "
        "Вставте одне з них або запустіть застосунок з Ollama."
    ],
}


def text_reply(text: str) -> LlmResponse:
    return LlmResponse(content=types.Content(role="model", parts=[types.Part(text=text)]))


class ReplayTeam(BaseLlm):
    """Знаходить найближче записане звернення і повертає збережені відповіді агентів."""

    records: list[dict] = Field(default_factory=list)
    delay: float = 0.0
    current: dict = Field(default_factory=dict)

    def pick(self, instruction: str) -> dict:
        embedder = HashEmbedder()
        request = instruction.split("Bug report from a user:")[1].split("\nTurn it into")[0]
        vector = embedder.embed_query(request)
        scored = [
            (sum(a * b for a, b in zip(vector, embedder.embed_query(r["request"]), strict=True)), r)
            for r in self.records
        ]
        score, best = max(scored, key=lambda x: x[0], default=(0, {}))
        return best if score > 0.6 else {"bug": UNKNOWN}

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        await asyncio.sleep(self.delay)
        instruction = str(llm_request.config.system_instruction or "")
        if REPRODUCER in instruction:
            self.current = self.pick(instruction)
        keys = {
            REPRODUCER: "bug",
            CLASSIFIER: "classification",
            IMPACT_ANALYST: "impact",
            LEAD: "triage",
        }
        key = next(k for marker, k in keys.items() if marker in instruction)
        yield text_reply(json.dumps(self.current[key], ensure_ascii=False))


class ExtractiveKb(BaseLlm):
    """Шукає за самим питанням і відповідає текстом найближчого фрагмента."""

    delay: float = 0.0

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        await asyncio.sleep(self.delay)
        last = llm_request.contents[-1].parts[0]
        if last.function_response:
            found = FRAGMENT.search(str(last.function_response.response.get("result", "")))
            answer = f"{found[2]} {found[1]}" if found else "У базі знань немає відповіді."
            yield text_reply(answer)
            return
        call = types.FunctionCall(name="search_knowledge", args={"query": last.text})
        yield LlmResponse(
            content=types.Content(role="model", parts=[types.Part(function_call=call)])
        )
