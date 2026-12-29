"""Наскрізний тест у справжньому браузері: демонстраційний режим від листа до бази знань.

uv run pytest e2e     (потрібен Chrome)
"""

import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect, sync_playwright

from tests.usability import REPORT

ROOT = Path(__file__).resolve().parents[1]
PORT = 8599
URL = f"http://localhost:{PORT}"


@pytest.fixture(scope="module")
def server():
    process = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", "tests/demo_app.py", f"--server.port={PORT}"],
        cwd=ROOT,
    )
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"{URL}/_stcore/health", timeout=1)
                break
            except OSError:
                time.sleep(1)
        yield URL
    finally:
        process.terminate()
        process.wait()


@pytest.fixture
def page(server):
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1360, "height": 900}, accept_downloads=True)
        page.goto(server)
        yield page
        browser.close()


def test_from_report_to_knowledge_base(page: Page):
    # UC1: питання до бази знань
    chat = page.get_by_placeholder("Ваше питання")
    expect(chat).to_be_visible(timeout=60_000)
    chat.fill("Яку severity отримує подвійний платіж?")
    chat.press("Enter")
    source = page.get_by_role("link", name="Правила тріажу#Гроші та оплата").first
    expect(source).to_be_visible(timeout=30_000)
    assert source.get_attribute("href").startswith("obsidian://open?vault=kb-vault&file=")

    # UC2: тріаж звернення
    page.get_by_role("tab", name="Тріаж звернення").click()
    page.get_by_role("textbox", name="Текст звернення").fill(REPORT)
    page.get_by_role("button", name="Запустити тріаж").click()
    expect(page.get_by_text("Кроки відтворення").first).to_be_visible(timeout=60_000)

    # UC3: файл для трекера
    with page.expect_download() as download:
        page.get_by_role("button", name="Завантажити .json для трекера").click()
    assert '"labels"' in Path(download.value.path()).read_text(encoding="utf-8")

    # UC4: без підтвердження зберегти не можна
    save = page.get_by_role("button", name="Зберегти в базу знань")
    expect(save).to_be_disabled()
    name = page.get_by_label("Ваше ім'я")
    name.fill("Тест")
    name.press("Tab")
    page.get_by_text("Я перевірив кроки, severity і priority").click()
    expect(save).to_be_enabled()
    save.click()
    expect(page.get_by_text("Збережено в базу знань: Inbox/WB-01")).to_be_visible(timeout=30_000)
