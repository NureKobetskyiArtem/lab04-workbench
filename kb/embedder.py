"""Моделі ембедингів: Ollama для роботи, HashEmbedder для тестів без мережі."""

import hashlib
import math
import os
import re
from typing import Protocol

import httpx2


class Embedder(Protocol):
    name: str  # потрапляє в метадані колекції

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]


# Префікси задають тип задачі: документ кодується інакше, ніж запит.
# Це той самий прийом, що й task_type у Gemini. Для моделей без префіксів тут порожньо.
PREFIXES = {
    "embeddinggemma": ("title: none | text: ", "task: search result | query: "),
}


class OllamaEmbedder:
    """Локальна модель ембедингів через REST API Ollama: дані не залишають комп'ютер."""

    def __init__(
        self,
        model: str = "embeddinggemma",
        dim: int = 768,
        batch_size: int = 16,
        base: str | None = None,
    ):
        self.model, self.dim, self.batch_size = model, dim, batch_size
        self.name = f"{model}:{dim}"
        self.calls = 0  # лічильник запитів до моделі
        self.base = base or os.getenv("OLLAMA_API_BASE", "http://localhost:11434")
        self.doc_prefix, self.query_prefix = PREFIXES.get(model.split(":")[0], ("", ""))

    def _embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            self.calls += 1
            response = httpx2.post(
                f"{self.base}/api/embed",
                json={"model": self.model, "input": texts[i : i + self.batch_size]},
                timeout=300,
            )
            response.raise_for_status()
            vectors += [_normalize(v[: self.dim]) for v in response.json()["embeddings"]]
        return vectors

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed([self.doc_prefix + t for t in texts])

    def embed_query(self, text: str) -> list[float]:
        return self._embed([self.query_prefix + text])[0]


class HashEmbedder:
    """Детерміновані «ембединги» з триграм символів. Лише для тестів:
    відображають лексичну, а не смислову схожість."""

    def __init__(self, dim: int = 512):
        self.dim = dim
        self.name = f"hash-trigram:{dim}"
        self.calls = 0

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        for word in re.findall(r"\w+", text.lower()):
            padded = f"#{word}#"
            for i in range(len(padded) - 2):
                digest = hashlib.md5(padded[i : i + 3].encode()).digest()
                vector[int.from_bytes(digest[:4], "little") % self.dim] += 1.0
        return _normalize(vector)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        self.calls += 1
        return self._vector(text)
