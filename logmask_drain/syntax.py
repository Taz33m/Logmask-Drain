"""Keep a small set of delimiters for rendering, without changing mask spans."""
from __future__ import annotations

import re

from .models import MaskedLine, VariableSpan

_DURATION = re.compile(r"[0-9]+(?:\.[0-9]+)?[ \t]+(ms|s|sec|secs|seconds|m|min|mins|h|hr|hrs)", re.I | re.ASCII)
_TOKEN = re.compile(r"\S+")


def _decoration(span: VariableSpan, following: str) -> tuple[str, str] | None:
    # Never copy general matched text into the template. A compact duration
    # like 500ms is a single token, unlike a quantity with a separate unit.
    if span.type == "DURATION" and span.mask_name == "duration_with_unit":
        match = _DURATION.fullmatch(span.value)
        if match:
            return "", " " + match[1]
    if span.type == "QUOTED_STRING" and span.mask_name == "quoted_string":
        # The quoted subject in '...': explanation has visible delimiters.
        if following == ":" and len(span.value) >= 2 and span.value[0] == span.value[-1] in ("'", '"'):
            return span.value[0], span.value[0]
    if span.type == "PATH" and span.mask_name in ("absolute_path", "path_assignment", "windows_path"):
        if span.value.endswith((":", ",", ";")):
            return "", span.value[-1]
    return None


def syntax_hints(line: MaskedLine) -> dict[int, str]:
    """Map masked token positions to decorated tokens. Do not scan for placeholder
    strings alone, since the input can contain literal lookalikes.
    """
    if not any(v.type in {"DURATION", "QUOTED_STRING", "PATH"} for v in line.variables):
        return {}
    offset = 0
    edges = {}
    for v in line.variables:
        pos = v.start + offset
        marker = f"<VAR:{v.type}>"
        if not line.masked.startswith(marker, pos):
            return {}  # Nonstandard replacements have no reliable offset mapping.
        offset += len(marker) - (v.end - v.start)
        pair = _decoration(v, line.masked[pos + len(marker):pos + len(marker) + 1])
        if pair:
            edges[pos] = edges.get(pos, "") + pair[0]
            edges[pos + len(marker)] = pair[1]
    if not edges:
        return {}
    hints = {}
    for index, token in enumerate(_TOKEN.finditer(line.masked)):
        start, end = token.span()
        inserts = [(p, edges[p]) for p in range(start, end + 1) if edges.get(p)]
        if inserts:
            value = token[0]
            for position, text in reversed(inserts):
                cut = position - start
                value = value[:cut] + text + value[cut:]
            hints[index] = value
    return hints
