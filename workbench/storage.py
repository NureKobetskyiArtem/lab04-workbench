"""Журнал запусків у SQLite: метрики, оцінки, збережені картки."""

import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('ask', 'team')),
    created TEXT NOT NULL,
    input TEXT NOT NULL,
    output TEXT,
    llm_calls INTEGER,
    tokens INTEGER,
    seconds REAL,
    stop_reason TEXT,
    rating INTEGER CHECK (rating IN (0, 1)),
    saved_path TEXT,
    details TEXT
)"""


class HistoryStore:
    def __init__(self, path: Path | str):
        self.path = str(path)
        self._write(SCHEMA)

    def _write(self, sql: str, args: tuple = ()) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(sql, args)

    def _read(self, sql: str, args: tuple = ()) -> list[dict]:
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute(sql, args)]

    def add(
        self,
        kind: str,
        input_text: str,
        output: str,
        llm_calls: int,
        tokens: int,
        seconds: float,
        stop_reason: str = "",
        details: dict | None = None,
    ) -> str:
        run_id = uuid.uuid4().hex[:12]
        self._write(
            "INSERT INTO runs (id, kind, created, input, output, llm_calls, tokens, seconds,"
            " stop_reason, details) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id,
                kind,
                datetime.now().isoformat(timespec="seconds"),
                input_text,
                output,
                llm_calls,
                tokens,
                seconds,
                stop_reason,
                json.dumps(details or {}, ensure_ascii=False),
            ),
        )
        return run_id

    def rate(self, run_id: str, rating: int) -> None:
        self._write("UPDATE runs SET rating = ? WHERE id = ?", (rating, run_id))

    def mark_saved(self, run_id: str, path: str, details: dict) -> None:
        self._write(
            "UPDATE runs SET saved_path = ?, details = json_patch(details, ?) WHERE id = ?",
            (path, json.dumps(details, ensure_ascii=False), run_id),
        )

    def get(self, run_id: str) -> dict | None:
        rows = self._read("SELECT * FROM runs WHERE id = ?", (run_id,))
        return rows[0] if rows else None

    def list(self, limit: int = 100) -> list[dict]:
        return self._read(
            "SELECT id, kind, created, input, llm_calls, tokens, seconds, stop_reason, rating,"
            " saved_path FROM runs ORDER BY created DESC, rowid DESC LIMIT ?",
            (limit,),
        )

    def summary(self) -> dict:
        """AVG(rating) дає частку позитивних оцінок; запуски без оцінки не враховуються."""
        return self._read(
            "SELECT COUNT(*) AS runs, AVG(llm_calls) AS avg_calls, AVG(seconds) AS avg_seconds,"
            " SUM(tokens) AS tokens, AVG(rating) AS positive_share,"
            " COUNT(saved_path) AS saved FROM runs"
        )[0]
