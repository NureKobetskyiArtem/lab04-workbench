"""Параметри бази знань. Значення читаються з .env, у коді лише типові."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class KBConfig:
    vault_path: Path  # сховище Obsidian
    chroma_path: Path  # каталог даних Chroma
    collection: str = "obsidian_kb"  # 3-512 символів [a-zA-Z0-9._-]
    embed_model: str = "embeddinggemma"
    embed_dim: int = 768
    chunk_chars: int = 1200  # верхня межа розміру фрагмента
    top_k: int = 4  # скільки фрагментів повертати
    max_distance: float = 0.64  # поріг релевантності, відкалібровано на контрольному наборі
    chroma_host: str = ""  # "localhost:8000" вмикає режим клієнт-сервер


def load_config() -> KBConfig:
    vault = os.getenv("OBSIDIAN_VAULT")
    if not vault:
        raise RuntimeError("Задайте OBSIDIAN_VAULT у файлі .env")
    vault_path = Path(vault).expanduser().resolve()
    if not vault_path.is_dir():
        raise RuntimeError(f"Сховище не знайдено: {vault_path}")
    return KBConfig(
        vault_path=vault_path,
        chroma_path=Path(os.getenv("CHROMA_PATH", "./chroma_data")).expanduser().resolve(),
        collection=os.getenv("KB_COLLECTION", "obsidian_kb"),
        embed_model=os.getenv("EMBED_MODEL", "embeddinggemma"),
        embed_dim=int(os.getenv("EMBED_DIM", "768")),
        top_k=int(os.getenv("KB_TOP_K", "4")),
        max_distance=float(os.getenv("KB_MAX_DISTANCE", "0.64")),
        chroma_host=os.getenv("CHROMA_HOST", ""),
    )


def open_client(cfg: KBConfig):
    """Локальний каталог або сервер Chroma, якщо задано CHROMA_HOST."""
    import chromadb

    if cfg.chroma_host:
        host, _, port = cfg.chroma_host.partition(":")
        return chromadb.HttpClient(host=host, port=int(port or 8000))
    return chromadb.PersistentClient(path=str(cfg.chroma_path))
