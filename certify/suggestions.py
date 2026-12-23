"""Suggest tests for requirements that have none."""

from .graph import ComplianceGraph
from .llm import SUGGESTION_PROMPT, LanguageModel


def suggest_tests(graph: ComplianceGraph, model: LanguageModel, gaps: list[dict]) -> list[dict]:
    """Name one test per gap. Ids are assigned here, so they can't clash with existing tests."""
    taken = {test["id"] for test in graph.tests()}
    suggestions = []
    number = 1
    for gap in gaps:
        while f"T-{number:03d}" in taken:
            number += 1
        test_id = f"T-{number:03d}"
        taken.add(test_id)
        name = model.ask(SUGGESTION_PROMPT, gap["text"]).splitlines()
        suggestions.append(
            {
                "req_id": gap["id"],
                "req_text": gap["text"],
                "test_id": test_id,
                "test_name": (name[0].strip(" \"'`*") if name else "")[:200] or "Unnamed test",
                "status": "PENDING",
                "reason": gap.get("rule", "No test verifies this requirement"),
            }
        )
    return suggestions


def apply_suggestion(graph: ComplianceGraph, suggestion: dict) -> None:
    fields = [str(suggestion.get(key, "")).strip() for key in ("test_id", "test_name", "req_id")]
    if not all(fields):
        raise ValueError("A suggestion needs test_id, test_name and req_id")
    graph.add_test(*fields)
