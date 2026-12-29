"""Записує відповіді справжньої моделі з traces/ у tests/demo_data.json для демо-режиму."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    records = []
    for file in sorted((ROOT / "traces").glob("R*.json")):
        run = json.loads(file.read_text(encoding="utf-8"))
        state = run["result"]["state"]
        keys = ("bug", "classification", "impact", "triage")
        records.append({"request": run["input"]} | {k: state[k] for k in keys if state.get(k)})
    text = json.dumps(records, ensure_ascii=False, indent=1)
    (ROOT / "tests" / "demo_data.json").write_text(text + "\n", encoding="utf-8")
    print(f"записано звернень: {len(records)}")


if __name__ == "__main__":
    main()
