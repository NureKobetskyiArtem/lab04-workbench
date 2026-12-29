"""Контекст для команди агентів: правила тріажу і схожі відомі дефекти."""

from collections.abc import Callable

from kb.tools import NOT_FOUND, KnowledgeTools
from kb.vault import strip_wikilinks

RULE_TAG, DEFECT_TAG = "тріаж", "дефект"
# Розділи з описом проблеми: у нотаток-дефектів і в карток, збережених з Inbox
SYMPTOM_HEADINGS = ("Симптом", "Фактичний результат")


def build_context_search(
    tools: KnowledgeTools, rules_distance: float = 0.70, k: int = 2
) -> Callable[[str], str]:
    """Окремі пошуки за тегами: в одному спільному дефекти витісняли правила.

    Для правил поріг м'якший, бо тег уже звузив вибір до трьох нотаток.
    """
    rules_limit = max(rules_distance, tools.max_distance)

    def search(request: str) -> str:
        rules = tools.store.search(request, k, RULE_TAG)
        defects = [
            h
            for h in tools.store.search(request, 10 * k, DEFECT_TAG)
            if h.heading.split(" > ")[-1] in SYMPTOM_HEADINGS
        ][:k]
        hits = [h for h in rules if h.distance <= rules_limit]
        hits += [h for h in defects if h.distance <= tools.max_distance]
        return (
            "\n".join(
                f'<fragment source="[[{h.title}#{h.heading.split(" > ")[-1]}]]">\n'
                f"{strip_wikilinks(h.text)}\n</fragment>"
                for h in hits
            )
            or NOT_FOUND
        )

    return search
