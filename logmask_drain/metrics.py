"""Benchmark metrics for log parsing."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import Any

import regex


PLACEHOLDER_PATTERNS = [
    regex.compile(r"<VAR:[A-Za-z0-9_]+>"),
    regex.compile(r"<\*>"),
    regex.compile(r"<[^>\s]+>"),
    regex.compile(r"\{[A-Za-z0-9_]+\}"),
]


def normalize_generic_template(template: str) -> str:
    normalized = template
    for pattern in PLACEHOLDER_PATTERNS:
        normalized = pattern.sub("<*>", normalized)
    normalized = regex.sub(r"\s+", " ", normalized)
    return normalized.strip()


def normalize_typed_template(template: str) -> str:
    return regex.sub(r"\s+", " ", template).strip()


def parsing_accuracy_generic(predicted: list[str], truth: list[str]) -> float:
    if len(predicted) != len(truth):
        raise ValueError("predicted and truth lengths differ")
    if not truth:
        return 0.0
    correct = 0
    for predicted_template, truth_template in zip(predicted, truth):
        if normalize_generic_template(predicted_template) == normalize_generic_template(truth_template):
            correct += 1
    return correct / len(truth)


def parsing_accuracy_typed(predicted: list[str], truth: list[str]) -> float:
    if len(predicted) != len(truth):
        raise ValueError("predicted and truth lengths differ")
    if not truth:
        return 0.0
    correct = 0
    for predicted_template, truth_template in zip(predicted, truth):
        if normalize_typed_template(predicted_template) == normalize_typed_template(truth_template):
            correct += 1
    return correct / len(truth)


def grouping_diagnostics(predicted: list[str], truth: list[str]) -> dict[str, int]:
    """Count affected rows without enumerating pairs or disclosing line content."""
    if len(predicted) != len(truth):
        raise ValueError("predicted and truth lengths differ")
    cells = Counter(zip(predicted, truth))
    predicted_sizes = Counter(predicted)
    truth_sizes = Counter(truth)
    exact = merged = split = both = groups = 0
    for (cluster, event), count in cells.items():
        # The intersection is the entire group on each side iff both sets agree.
        mixes_events = predicted_sizes[cluster] > count
        fragments_event = truth_sizes[event] > count
        if mixes_events:
            merged += count
        if fragments_event:
            split += count
        if mixes_events and fragments_event:
            both += count
        if not mixes_events and not fragments_event:
            exact += count
            groups += 1
    return {
        "exact_rows": exact, "merged_rows": merged, "split_rows": split, "both_rows": both,
        "exact_groups": groups, "predicted_groups": len(predicted_sizes), "true_groups": len(truth_sizes),
    }


def grouping_accuracy_exact(predicted_clusters: list[str], truth_clusters: list[str]) -> float:
    counts = grouping_diagnostics(predicted_clusters, truth_clusters)
    return counts["exact_rows"] / len(truth_clusters) if truth_clusters else 0.0


def _span_data(span: Any) -> Mapping[str, Any]:
    if isinstance(span, Mapping):
        return span
    if hasattr(span, "model_dump"):
        return span.model_dump(mode="json")
    raise TypeError("span must be a mapping or Pydantic model")


def _span_key(span: Any, *, typed: bool) -> tuple[Any, ...]:
    data = _span_data(span)
    base = (int(data["start"]), int(data["end"]))
    if typed:
        return (*base, str(data["type"]))
    return base


def variable_span_f1(
    predicted: list[list[Any]],
    truth: list[list[Any]],
    *,
    typed: bool = True,
) -> dict[str, float | int]:
    """Exact variable-span precision/recall/F1.

    The metric compares per-line `(start, end, type)` tuples by default. Set
    `typed=False` to compare only exact character boundaries.
    """

    if len(predicted) != len(truth):
        raise ValueError("predicted and truth lengths differ")

    predicted_count = 0
    truth_count = 0
    true_positive = 0

    for predicted_line, truth_line in zip(predicted, truth):
        predicted_keys = {_span_key(span, typed=typed) for span in predicted_line}
        truth_keys = {_span_key(span, typed=typed) for span in truth_line}
        predicted_count += len(predicted_keys)
        truth_count += len(truth_keys)
        true_positive += len(predicted_keys & truth_keys)

    if predicted_count == 0 and truth_count == 0:
        precision = recall = f1 = 1.0
    else:
        precision = true_positive / predicted_count if predicted_count else 0.0
        recall = true_positive / truth_count if truth_count else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0

    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "true_positive": true_positive,
        "predicted_count": predicted_count,
        "truth_count": truth_count,
    }
