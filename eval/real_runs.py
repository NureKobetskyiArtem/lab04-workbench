"""Справжні запуски через сервісний шар: журнал, звіти і трасування.

uv run python -m eval.real_runs [--only R1,R2,Q1]
"""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from workbench.service import build_service

HERE = Path(__file__).parent
TRACES = HERE.parent / "traces"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default="")
    only = set(filter(None, parser.parse_args().only.split(",")))
    service = build_service()
    TRACES.mkdir(exist_ok=True)

    def log(event: dict) -> None:
        print(
            f"{event['t']:>7}  {event['node']:<18} {event['route'] or '-'}",
            *event["tools"],
            flush=True,
        )

    questions = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    requests = json.loads((HERE / "requests.json").read_text(encoding="utf-8"))
    jobs = [(f"Q{i}", q, service.ask) for i, q in enumerate(questions, 1)]
    jobs += [(r["id"], r["request"], service.run_team) for r in requests]
    for name, text, method in jobs:
        if only and name not in only:
            continue
        print(f"== {name}: {text}", flush=True)
        run = method(text, log)
        output = getattr(run, "report", None) or run.text
        print(output, "\n", flush=True)
        data = {"id": name, "run_id": run.run_id, "input": text, "output": output}
        data["result"] = asdict(run.result)
        (TRACES / f"{name}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
