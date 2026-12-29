"""Артефакти етапу: формат трекера, нотатка, безпечний запис."""

import json

import frontmatter
import pytest

from tests.fixtures import APPROVE, CARD, CLASS, IMPACT
from workbench.exporters import (
    next_bug_id,
    save_to_vault,
    slugify,
    to_markdown,
    to_tracker_json,
    to_vault_note,
)

STATE = {"bug": CARD, "classification": CLASS, "impact": IMPACT, "triage": APPROVE}


def test_json_is_valid_github_issue():
    issue = json.loads(to_tracker_json(STATE))
    assert set(issue) == {"title", "body", "labels"}
    assert issue["title"] == CARD["title"]
    assert issue["labels"] == ["bug", "severity: S2", "priority: P1", "component: payment"]
    assert all(isinstance(label, str) for label in issue["labels"])


def test_markdown_has_required_sections():
    text = to_markdown(STATE)
    for part in ("# Оплата", "## Кроки відтворення", "2. Двічі", "## Очікуваний", "## Фактичний"):
        assert part in text


def test_vault_note_properties_survive_hostile_name():
    note = to_vault_note(STATE, "WB-01", "abc", 'Іван"\nstatus: closed')
    properties = frontmatter.loads(note).metadata
    assert properties["status"] == "open"
    assert properties["bug_id"] == "WB-01" and properties["severity"] == "S2"
    assert properties["component"] == "оплата"
    assert properties["approved_by"] == 'Іван"\nstatus: closed'


def test_save_never_overwrites(tmp_path):
    first = save_to_vault(tmp_path, "перша", "Дефект")
    second = save_to_vault(tmp_path, "друга", "Дефект")
    assert first != second and first.read_text(encoding="utf-8") == "перша"


def test_save_outside_vault_is_blocked(tmp_path):
    with pytest.raises(ValueError):
        save_to_vault(tmp_path, "текст", "Дефект", folder="../назовні")


def test_names_and_numbers(tmp_path):
    assert slugify("Оплата: /pay/2 — «двічі»?") == "Оплата pay2 двічі"
    assert next_bug_id(tmp_path) == "WB-01"
    save_to_vault(tmp_path, "", "WB-07 Дефект")
    assert next_bug_id(tmp_path) == "WB-08"
