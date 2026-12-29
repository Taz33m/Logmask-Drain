"""End-to-end masking and parsing pipeline."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .drain_adapter import get_parser
from .masking import Masker
from .models import MaskBundle, ParsedLine, ParserMetadata


@dataclass(frozen=True)
class ParseDiagnostics:
    runtime_timeout_count: int = 0
    runtime_timeouts_by_mask: dict[str, int] | None = None

    def timeout_summary(self) -> str:
        if not self.runtime_timeout_count:
            return "no runtime regex timeouts"
        masks = self.runtime_timeouts_by_mask or {}
        mask_summary = ", ".join(f"{name}={count}" for name, count in sorted(masks.items()))
        return f"{self.runtime_timeout_count} runtime regex timeout(s)" + (f" ({mask_summary})" if mask_summary else "")


def _field_key(text: str, fields: tuple[str, ...], line: int) -> tuple:
    """Keep token positions as well as values so merging cannot erase a moved field."""
    tokens = text.split()
    key = []
    for field in fields:
        hits = []
        for pos, token in enumerate(tokens):
            for prefix in (field + "=", field + ":"):
                if not token.startswith(prefix):
                    continue
                value = token[len(prefix):]
                if not value and prefix.endswith(":") and pos + 1 < len(tokens):
                    value = tokens[pos + 1]
                hits.append((pos, token, value))
        if len(hits) != 1 or not re.fullmatch(r"[A-Za-z0-9_.+-]+", hits[0][2]):
            raise ValueError(f"Line {line}: expected exactly one plain, unmasked {field} field")
        key.append(hits[0])
    return tuple(key)


def parse_lines_with_diagnostics(
    lines: list[str],
    bundle: MaskBundle,
    *,
    engine: str = "simple_drain",
    similarity_threshold: float = 0.4,
    template_id_mode: str = "sequential",
    strict_runtime: bool = False,
    preserve_fields: tuple[str, ...] = (),
) -> tuple[list[ParsedLine], ParseDiagnostics]:
    masker = Masker(bundle)
    masked_lines = masker.mask_lines(lines)
    diagnostics = ParseDiagnostics(
        runtime_timeout_count=masker.timeout_count,
        runtime_timeouts_by_mask=dict(sorted(masker.timeouts_by_mask.items())),
    )
    if strict_runtime and diagnostics.runtime_timeout_count:
        raise RuntimeError(
            f"{diagnostics.timeout_summary()}; re-run without --strict-runtime to allow under-masked lines."
        )

    fields = tuple(sorted(set(preserve_fields)))
    if fields and engine not in ("simple_drain", "anchored", "structured"):
        raise ValueError("--preserve-field requires simple_drain, anchored or structured")
    if any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", f) for f in fields):
        raise ValueError("Invalid field name")
    parser = get_parser(engine, similarity_threshold=similarity_threshold)
    texts = [line.masked for line in masked_lines]
    if fields:
        partitions = []
        for number, row in enumerate(masked_lines, 1):
            raw = _field_key(row.raw, fields, number)
            masked = _field_key(row.masked, fields, number)
            # Other masks can collapse several words, shifting token positions.
            if any(a[1:] != b[1:] for a, b in zip(raw, masked)):
                raise ValueError(f"Line {number}: a mask changed a preserved field")
            partitions.append(masked)
        assignments = parser.parse_all(texts, template_id_mode=template_id_mode, partitions=partitions)
    else:
        assignments = parser.parse_all(texts, template_id_mode=template_id_mode)
    metadata = ParserMetadata(
        engine=parser.engine,
        assignment_policy="batch_final" if engine == "drain3" else None,
        preserve_fields=list(fields),
        engine_version=parser.engine_version,
        similarity_threshold=similarity_threshold,
        tokenizer_version=parser.tokenizer_version,
        template_id_mode=template_id_mode,
        runtime_mask_sha256=masker.runtime_hash,
        runtime_timeout_count=diagnostics.runtime_timeout_count,
        runtime_timeouts_by_mask=diagnostics.runtime_timeouts_by_mask or {},
    )
    parsed: list[ParsedLine] = []
    for masked, assignment in zip(masked_lines, assignments):
        parsed.append(
            ParsedLine(
                line_id=masked.line_id,
                raw=masked.raw,
                masked=masked.masked,
                template_id=assignment.template_id,
                template_hash=assignment.template_hash,
                template=assignment.template,
                parser=metadata,
                variables=masked.variables,
            )
        )
    return parsed, diagnostics


def parse_lines(
    lines: list[str],
    bundle: MaskBundle,
    *,
    engine: str = "simple_drain",
    similarity_threshold: float = 0.4,
    template_id_mode: str = "sequential",
    preserve_fields: tuple[str, ...] = (),
) -> list[ParsedLine]:
    parsed, _diagnostics = parse_lines_with_diagnostics(
        lines,
        bundle,
        engine=engine,
        preserve_fields=preserve_fields,
        similarity_threshold=similarity_threshold,
        template_id_mode=template_id_mode,
    )
    return parsed


def parse_raw_lines(
    lines: list[str],
    *,
    engine: str = "simple_drain",
    similarity_threshold: float = 0.4,
    template_id_mode: str = "sequential",
) -> list[str]:
    parser = get_parser(engine, similarity_threshold=similarity_threshold)
    assignments = parser.parse_all(lines, template_id_mode=template_id_mode)
    return [assignment.template for assignment in assignments]
