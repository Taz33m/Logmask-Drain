"""Reports, inspection summaries, and drift signals."""

from __future__ import annotations

import math
from collections import Counter
from typing import Any

from .models import ParsedLine


def _entropy(counter: Counter[str]) -> float:
    total = sum(counter.values())
    if total == 0:
        return 0.0
    return -sum((count / total) * math.log2(count / total) for count in counter.values())


def _recommendations(
    *,
    line_count: int,
    singleton_template_count: int,
    mask_coverage: float,
    unmasked_high_cardinality_rate: float,
    top_unmasked_high_cardinality_tokens: list[dict[str, Any]],
    variables_by_type: Counter[str],
    runtime_timeout_count: int,
) -> list[dict[str, str]]:
    recommendations: list[dict[str, str]] = []

    if line_count == 0:
        return [
            {
                "severity": "info",
                "code": "empty_input",
                "message": "No parsed lines were provided; run parse before report.",
            }
        ]

    if not variables_by_type:
        recommendations.append(
            {
                "severity": "warning",
                "code": "no_variables_extracted",
                "message": "No variables were extracted; validate that the mask bundle matches this log source.",
            }
        )

    if runtime_timeout_count:
        recommendations.append(
            {
                "severity": "warning",
                "code": "runtime_regex_timeouts",
                "message": "Runtime regex timeouts occurred during parsing; inspect masks and consider re-running parse with --strict-runtime.",
            }
        )

    if singleton_template_count:
        recommendations.append(
            {
                "severity": "info",
                "code": "inspect_singletons",
                "message": "Inspect singleton template examples; repeated singleton shapes often indicate missing contextual masks.",
            }
        )

    if unmasked_high_cardinality_rate >= 0.25 and top_unmasked_high_cardinality_tokens:
        recommendations.append(
            {
                "severity": "info",
                "code": "review_high_cardinality_tokens",
                "message": "Review top unmasked high-cardinality tokens; mask true identifiers but preserve semantic constants such as status codes and versions.",
            }
        )

    if mask_coverage < 0.05:
        recommendations.append(
            {
                "severity": "info",
                "code": "low_mask_coverage",
                "message": "Mask coverage is low; this may be correct for static logs, but variable-heavy logs likely need more masks.",
            }
        )
    elif mask_coverage > 0.75:
        recommendations.append(
            {
                "severity": "warning",
                "code": "high_mask_coverage",
                "message": "Mask coverage is very high; check for over-broad masks that may erase useful template structure.",
            }
        )

    if not recommendations:
        recommendations.append(
            {
                "severity": "info",
                "code": "no_obvious_tuning_actions",
                "message": "No obvious report-level tuning actions were detected.",
            }
        )

    return recommendations


def summarize_parsed(lines: list[ParsedLine]) -> dict[str, Any]:
    template_counts = Counter(line.template_hash for line in lines)
    template_text = {line.template_hash: line.template for line in lines}
    template_line_id: dict[str, int] = {}
    variables_by_type: Counter[str] = Counter()
    masked_chars_by_type: Counter[str] = Counter()
    unmasked_tokens: Counter[str] = Counter()
    masked_chars = 0
    raw_chars = 0
    runtime_timeout_count = 0
    runtime_timeouts_by_mask: dict[str, int] = {}
    for line in lines:
        raw_chars += len(line.raw)
        if line.parser.runtime_timeout_count > runtime_timeout_count:
            runtime_timeout_count = line.parser.runtime_timeout_count
            runtime_timeouts_by_mask = dict(line.parser.runtime_timeouts_by_mask)
        template_line_id.setdefault(line.template_hash, line.line_id)
        for variable in line.variables:
            variables_by_type[variable.type] += 1
            span_length = variable.end - variable.start
            masked_chars += span_length
            masked_chars_by_type[variable.type] += span_length
        for token in line.masked.split():
            if "<VAR:" in token:
                continue
            unmasked_tokens[token] += 1
    top_templates = [
        {
            "template_hash": template_hash,
            "template": template_text[template_hash],
            "count": count,
        }
        for template_hash, count in template_counts.most_common(10)
    ]
    mask_coverage_by_type = {
        key: {
            "count": variables_by_type[key],
            "masked_chars": masked_chars_by_type[key],
            "coverage": masked_chars_by_type[key] / raw_chars if raw_chars else 0.0,
        }
        for key in sorted(variables_by_type)
    }
    singleton_template_examples = [
        {
            "line_id": template_line_id[template_hash],
            "template_hash": template_hash,
            "template": template_text[template_hash],
        }
        for template_hash, count in sorted(template_counts.items(), key=lambda item: (template_line_id[item[0]], item[0]))
        if count == 1
    ][:10]
    singleton_unmasked_tokens = sorted(token for token, count in unmasked_tokens.items() if count == 1)
    mask_coverage = masked_chars / raw_chars if raw_chars else 0.0
    high_cardinality_rate = unmasked_high_cardinality_token_rate(lines)
    top_unmasked_high_cardinality_tokens = [
        {"token": token, "count": unmasked_tokens[token]} for token in singleton_unmasked_tokens[:10]
    ]
    return {
        "line_count": len(lines),
        "unique_template_count": len(template_counts),
        "singleton_template_count": sum(1 for count in template_counts.values() if count == 1),
        "variables_by_type": dict(sorted(variables_by_type.items())),
        "mask_coverage": mask_coverage,
        "mask_coverage_by_type": mask_coverage_by_type,
        "runtime_timeout_count": runtime_timeout_count,
        "runtime_timeouts_by_mask": runtime_timeouts_by_mask,
        "unmasked_high_cardinality_token_rate": high_cardinality_rate,
        "top_unmasked_high_cardinality_tokens": top_unmasked_high_cardinality_tokens,
        "singleton_template_examples": singleton_template_examples,
        "top_templates": top_templates,
        "template_entropy": _entropy(template_counts),
        "recommendations": _recommendations(
            line_count=len(lines),
            singleton_template_count=sum(1 for count in template_counts.values() if count == 1),
            mask_coverage=mask_coverage,
            unmasked_high_cardinality_rate=high_cardinality_rate,
            top_unmasked_high_cardinality_tokens=top_unmasked_high_cardinality_tokens,
            variables_by_type=variables_by_type,
            runtime_timeout_count=runtime_timeout_count,
        ),
    }


def _distribution(lines: list[ParsedLine]) -> Counter[str]:
    return Counter(line.template_hash for line in lines)


def _jensen_shannon(left: Counter[str], right: Counter[str]) -> float:
    keys = set(left) | set(right)
    left_total = sum(left.values()) or 1
    right_total = sum(right.values()) or 1
    left_probs = {key: left[key] / left_total for key in keys}
    right_probs = {key: right[key] / right_total for key in keys}
    mid_probs = {key: (left_probs[key] + right_probs[key]) / 2 for key in keys}

    def kl(p: dict[str, float], q: dict[str, float]) -> float:
        total = 0.0
        for key, value in p.items():
            if value > 0 and q[key] > 0:
                total += value * math.log2(value / q[key])
        return total

    return (kl(left_probs, mid_probs) + kl(right_probs, mid_probs)) / 2


def unmasked_high_cardinality_token_rate(lines: list[ParsedLine]) -> float:
    counts: Counter[str] = Counter()
    total = 0
    for line in lines:
        for token in line.masked.split():
            if "<VAR:" in token:
                continue
            counts[token] += 1
            total += 1
    if total == 0:
        return 0.0
    high_cardinality = sum(count for token, count in counts.items() if count == 1)
    return high_cardinality / total


def drift_report(old: list[ParsedLine], new: list[ParsedLine]) -> dict[str, Any]:
    old_summary = summarize_parsed(old)
    new_summary = summarize_parsed(new)
    def settings(row: ParsedLine) -> tuple:
        meta = row.parser
        return (meta.engine, meta.engine_version, meta.tokenizer_version, meta.similarity_threshold,
                meta.assignment_policy, meta.runtime_mask_sha256, tuple(sorted(meta.preserve_fields)))

    reasons = []
    if not old or not new:
        reasons.append("empty_batch")
    if len({settings(r) for batch in (old, new) for r in batch}) > 1:
        reasons.append("parser_or_masks_changed")
    if any(r.parser.runtime_timeout_count for batch in (old, new) for r in batch):
        reasons.append("mask_timeout")
    old_hashes = set(_distribution(old))
    new_hashes = _distribution(new)
    new_template_lines = sum(count for key, count in new_hashes.items() if key not in old_hashes)
    first = {}
    for number, row in enumerate(new, 1):
        if row.template_hash not in old_hashes:
            first.setdefault(row.template_hash, number)
    variable_keys = set(old_summary["variables_by_type"]) | set(new_summary["variables_by_type"])
    variable_delta = {
        key: new_summary["variables_by_type"].get(key, 0) - old_summary["variables_by_type"].get(key, 0)
        for key in sorted(variable_keys)
    }
    return {
        "comparison_warnings": reasons,
        "new_template_count": len(first),
        "removed_template_count": len(old_hashes - new_hashes.keys()),
        "new_template_lines": new_template_lines,
        "top_new_templates": [
            {"template_hash": key, "count": new_hashes[key], "first_row": first[key]}
            for key in sorted(first, key=lambda k: (-new_hashes[k], first[k]))[:10]
        ],
        "new_template_rate": new_template_lines / len(new) if new else 0.0,
        "singleton_template_rate_old": old_summary["singleton_template_count"] / len(old) if old else 0.0,
        "singleton_template_rate_new": new_summary["singleton_template_count"] / len(new) if new else 0.0,
        "template_entropy_delta": new_summary["template_entropy"] - old_summary["template_entropy"],
        "variable_distribution_delta": variable_delta,
        "mask_coverage_delta": new_summary["mask_coverage"] - old_summary["mask_coverage"],
        "unmasked_high_cardinality_token_rate_old": unmasked_high_cardinality_token_rate(old),
        "unmasked_high_cardinality_token_rate_new": unmasked_high_cardinality_token_rate(new),
        "template_frequency_jsd": _jensen_shannon(_distribution(old), _distribution(new)),
    }
