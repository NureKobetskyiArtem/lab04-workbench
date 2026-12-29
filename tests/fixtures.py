"""Готові відповіді агентів для тестів."""

REQUEST = "Відкрив бронювання 12, двічі натиснув «Оплатити», гроші списали двічі."

# Унікальні фрагменти інструкцій, за якими підмінна модель впізнає агента
REPRODUCER = "writes reproduction steps"
CLASSIFIER = "defect classifier"
IMPACT_ANALYST = "business impact analyst"
LEAD = "You are the triage lead"

CARD = {
    "title": "Оплата: бронювання можна сплатити двічі",
    "steps": ["Відкрити бронювання 12", "Двічі натиснути «Оплатити»"],
    "expected": "Створено один платіж",
    "actual": "Створено два платежі",
    "missing_info": [],
}
CLASS = {"component": "payment", "bug_type": "logic", "severity": "S2", "reason": "Гроші"}
IMPACT = {
    "affected": "Гості, які платять онлайн",
    "money_or_data_risk": True,
    "workaround": "немає",
    "priority": "P1",
}
APPROVE = {
    "decision": "APPROVE",
    "severity": "S2",
    "priority": "P1",
    "reason": "Гість втрачає гроші",
    "comments": [],
}
REVISE = {**APPROVE, "decision": "REVISE", "comments": ["Додай суму платежу"]}


def script(card=(CARD,), lead=(APPROVE,)) -> dict:
    return {REPRODUCER: list(card), CLASSIFIER: [CLASS], IMPACT_ANALYST: [IMPACT], LEAD: list(lead)}
