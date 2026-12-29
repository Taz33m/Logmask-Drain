"""Recover syntax inside masked token columns after anchored clustering."""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .template_id import normalize_template

WILD = "<*>"
_KEY = re.compile(r"([A-Za-z_][A-Za-z0-9_.-]*=)")
_FIELD_LIST = re.compile(r"(?:[A-Za-z_][A-Za-z0-9_.-]*=[^,]*,)+[A-Za-z_][A-Za-z0-9_.-]*=[^,]*")
_TRAILING = """)]}>.,;:"'"""
_PREFIX = re.compile(r"""^[('"\[{]+""")
_PAIR = re.compile(r"[^()\s]+\([^()]*\)[.,;]?")
_VERSION = re.compile(r'[A-Z]+/\d+(?:\.\d+)+(["\']?)')
_ENDPOINT = re.compile(r"(?:[\w-]+(?:\.[\w-]+)+|<VAR:IP>):\d+")
_COLON_VALUE = re.compile(r"([a-zA-Z_][a-zA-Z0-9_]*:)-?\d+(?:\.\d+)?([,;>]?)")
_QUANTITY = re.compile(r"\([+-]?\d+(?:\.\d+)?")
_UNIT = re.compile(r"[KMGTPE]?i?[bB]\)")
_NUMBER = re.compile(r"-?\d+([,;:)]+)?")


def _shape(value: str) -> str:
    """Only emit recognized field names and delimiters, never a shared value prefix."""
    if _FIELD_LIST.fullmatch(value):
        return ",".join(field.partition("=")[0] + "=" + WILD for field in value.split(","))
    colon = _COLON_VALUE.fullmatch(value)
    if colon:
        return colon[1] + WILD + colon[2]
    if _PAIR.fullmatch(value) and "=" not in value:
        return WILD + "(" + WILD + ")" + value.partition(")")[2]
    leading = _PREFIX.match(value)
    prefix = leading[0] if leading else ""
    value = value[len(prefix):]
    key = _KEY.match(value)
    if key:
        prefix += key[1]
        value = value[len(key[1]):]
        opening = _PREFIX.match(value)
        if opening:
            prefix += opening[0]
            value = value[len(opening[0]):]
    # A typed placeholder's closing angle bracket is not a delimiter.
    tail = value[len(value.rstrip(_TRAILING)):]
    if "<VAR:" in value or WILD in value:
        tail = tail.lstrip(">")
    return prefix + WILD + tail


def _column(original: str, values: set[str], in_record: bool) -> str:
    if original == WILD:
        shapes = {_shape(v) for v in values}
        return next(iter(shapes)) if len(shapes) == 1 else WILD
    if original == "<VAR:PATH>/":
        return WILD
    if _ENDPOINT.fullmatch(original):
        return WILD
    version = _VERSION.fullmatch(original)
    if version:
        return WILD + version[1]
    if in_record and _KEY.match(original) and "<VAR:" not in original:
        return _shape(original)
    number = _NUMBER.fullmatch(original)
    if number and (number[1] or len(original) >= 4):
        return WILD + (number[1] or "")
    return original


def _render(template: str, members: list[str], protected: set[int]) -> str:
    original = template.split()
    columns = [set() for _ in original]
    for member in members:
        for values, token in zip(columns, member.split(), strict=True):
            values.add(token)
    # Only generalize constant fields inside a run of assignments with evidence
    # of variation. An isolated constant such as status=200 stays literal.
    record = set()
    start = 0
    for i in range(len(columns) + 1):
        if i < len(columns) and all(_KEY.match(v) for v in columns[i]):
            continue
        if i - start >= 3 and WILD in original[start:i]:
            record.update(range(start, i))
        start = i + 1
    result = []
    i = 0
    while i < len(columns):
        if i in protected:
            result.append(original[i])
        elif (i + 1 < len(columns) and i + 1 not in protected
              and all(_QUANTITY.fullmatch(v) for v in columns[i])
              and all(_UNIT.fullmatch(v) for v in columns[i+1])):
            result.append("(" + WILD + ")")
            i += 1
        else:
            result.append(_column(original[i], columns[i], i in record))
        i += 1
    return normalize_template(" ".join(result))


def refine(lines: list[str], templates: list[str], partitions: list[tuple] | None = None) -> dict[str, str]:
    """One output per original group. Reserve prior names so fallback is always safe."""
    members = defaultdict(list)
    protected = defaultdict(set)
    for i, (line, template) in enumerate(zip(lines, templates, strict=True)):
        members[template].append(line)
        if partitions is not None:
            for pos, token, _ in partitions[i]:
                protected[template].add(pos)
                if token.endswith(("=", ":")):
                    protected[template].add(pos + 1)
    proposed = {key: _render(key, rows, protected[key]) for key, rows in members.items()}
    counts = Counter(proposed.values())
    return {old: new if new not in members and counts[new] == 1 else old
            for old, new in proposed.items()}
