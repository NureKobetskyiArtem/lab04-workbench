"""System Usability Scale (Brooke, 1996): 10 тверджень, відповіді 1-5.

uv run python -m eval.sus eval/sus_responses.csv     формат: respondent,q1,...,q10
"""

import csv
import statistics
import sys

STATEMENTS = [
    "Я хотів би часто користуватися цією системою.",
    "Система надмірно складна.",
    "Системою легко користуватися.",
    "Щоб користуватися системою, мені потрібна допомога технічного фахівця.",
    "Функції системи добре інтегровані між собою.",
    "У системі забагато непослідовностей.",
    "Більшість людей швидко навчиться користуватися цією системою.",
    "Системою дуже незручно користуватися.",
    "Користуючись системою, я почувався впевнено.",
    "Мені довелося багато чого вивчити, перш ніж почати користуватися системою.",
]


def sus_score(answers: list[int]) -> float:
    """Непарні твердження позитивні (відповідь - 1), парні негативні (5 - відповідь)."""
    if len(answers) != 10 or not all(1 <= a <= 5 for a in answers):
        raise ValueError("SUS needs 10 answers in range 1..5")
    return 2.5 * sum(a - 1 if i % 2 == 0 else 5 - a for i, a in enumerate(answers))


def main(path: str) -> None:
    scores = []
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if not row["q1"]:
                continue  # учасник ще не заповнив анкету
            scores.append(sus_score([int(row[f"q{i}"]) for i in range(1, 11)]))
            print(f"{row['respondent']}: {scores[-1]:.1f}")
    if not scores:
        sys.exit("Відповідей ще немає")
    print(f"\nSUS mean = {statistics.mean(scores):.1f}, n = {len(scores)}")


if __name__ == "__main__":
    main(sys.argv[1])
