"""Журнал запусків."""

import sqlite3

import pytest

from workbench.storage import HistoryStore


def test_history_metrics(tmp_path):
    history = HistoryStore(tmp_path / "h.db")
    first = history.add("ask", "питання", "відповідь", 2, 100, 1.0)
    second = history.add("team", "звернення", "звіт", 4, 300, 3.0, "approved", {"drafts": 1})
    history.add("team", "звернення", "звіт", 6, 0, 2.0)
    history.rate(first, 1)
    history.rate(second, 0)
    history.mark_saved(second, "Inbox/WB-01.md", {"corrected": True})
    summary = history.summary()
    assert (summary["runs"], summary["avg_calls"], summary["avg_seconds"]) == (3, 4, 2)
    assert summary["positive_share"] == 0.5  # запуск без оцінки не враховано
    assert summary["saved"] == 1
    assert '"drafts":1' in history.get(second)["details"]
    assert '"corrected":true' in history.get(second)["details"]


def test_invalid_values_are_rejected(tmp_path):
    history = HistoryStore(tmp_path / "h.db")
    run_id = history.add("ask", "п", "в", 1, 1, 1.0)
    with pytest.raises(sqlite3.IntegrityError):
        history.rate(run_id, 5)
    with pytest.raises(sqlite3.IntegrityError):
        history.add("other", "п", "в", 1, 1, 1.0)
