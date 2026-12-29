"""Recover syntax inside masked token columns after anchored clustering."""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .boundaries import boundary
from .template_id import normalize_template

WILD = "<*>"
CALL_START = re.compile(r"([A-Z][a-zA-Z0-9_]*\()([a-zA-Z]+|\d+),")
_INSTANCE = re.compile(r"\[([a-zA-Z][a-zA-Z0-9]*)_[a-zA-Z]*[0-9]+\]")
_OBJECT = re.compile(r"((?:[a-zA-Z_]\w*\.)*[A-Z]\w*\{)[^{}]+\}")
_KEY = re.compile(r"([A-Za-z_][A-Za-z0-9_.-]*=)")
_FIELD_LIST = re.compile(r"(?:[A-Za-z_][A-Za-z0-9_.-]*=[^,]*,)+[A-Za-z_][A-Za-z0-9_.-]*=[^,]*")
_TRAILING = """)]}>.,;:"'"""
_PREFIX = re.compile(r"""^[('"\[{]+""")
_PAIR = re.compile(r"[^()\s]+\([^()]*\)[.,;]?")
_VERSION = re.compile(r'[A-Z]+/\d+(?:\.\d+)+(["\']?)')
_COLON_VALUE = re.compile(r"([a-zA-Z_][a-zA-Z0-9_]*:)-?\d+(?:\.\d+)?([,;>]?)")
_QUANTITY = re.compile(r"(\(?)[+-]?\d+(?:\.\d+)?")
SIZE_UNIT = re.compile(r"(?:[kKMGTPE]i?)?[bB]([),.;:]*)")
_NUMBER = re.compile(r"-?\d+([,;:)]+)?")


def _shape(value: str) -> str:
    """Only emit recognized field names and delimiters, never a shared value prefix."""
    if shape := boundary(value, varying=True):
        return shape
    if arg := CALL_START.fullmatch(value):
        return arg[1] + WILD + ","
    if obj := _OBJECT.fullmatch(value):
        return obj[1] + WILD + "}"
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
    if value.startswith("<") or "<VAR:" in value or WILD in value:
        tail = tail.lstrip(">")
    return prefix + WILD + tail


def _column(original: str, values: set[str], in_record: bool) -> str:
    if original == WILD:
        # Require a numbered instance in every row, otherwise let _shape
        # keep just the enclosing brackets for a changing label.
        if len(values) > 1 and all(v.startswith("[") for v in values):
            labels = {m[1] if (m := _INSTANCE.fullmatch(v)) else None for v in values}
            if len(labels) == 1 and None not in labels:
                return f"[{labels.pop()}_<*>]"
        shapes = {_shape(v) for v in values}
        return next(iter(shapes)) if len(shapes) == 1 else WILD
    if shape := boundary(original, varying=False):
        return shape
    if (arg := CALL_START.fullmatch(original)) and arg[2].isdecimal():
        return arg[1] + WILD + ","
    if original == "<VAR:PATH>/":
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


def _measurement(numbers: set[str], units: set[str], annotation: bool) -> str | None:
    """Fold a scaled quantity into one slot, retaining shared outer delimiters."""
    prefixes = set()
    for value in numbers:
        match = _QUANTITY.fullmatch(value)
        if not match:
            return None
        prefixes.add(match[1])
    suffixes = set()
    for unit in units:
        match = SIZE_UNIT.fullmatch(unit)
        if not match:
            return None
        suffixes.add(match[1])
    if len(prefixes) != 1 or len(suffixes) != 1:
        return None
    prefix, suffix = prefixes.pop(), suffixes.pop()
    # Outside a size annotation, a stable unit can be a field label.
    if not (prefix or annotation or len(units) > 1):
        return None
    return prefix + WILD + suffix


def _render(template: str, members: list[str], protected: set[int], hints: dict[int, str]) -> str:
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
    depth = 0
    i = 0
    while i < len(columns):
        measurement = None
        if i + 1 < len(columns) and i not in protected and i + 1 not in protected:
            # A size in a parenthesis or prose ("with 1 GB") is a single
            # measurement. Keep stable field units such as "disk: 10 GB".
            annotation = depth > 0 or (i > 0 and original[i - 1] in {"with", "capacity", "size"})
            measurement = _measurement(columns[i], columns[i + 1], annotation)
        if measurement:
            token = measurement
            i += 2
        else:
            if i in protected:
                token = original[i]
            elif i in hints and original[i] != WILD:
                token = hints[i]
            else:
                token = _column(original[i], columns[i], i in record)
            i += 1
        result.append(token)
        depth = max(0, depth + token.count("(") - token.count(")"))
    return normalize_template(" ".join(result))


def refine(lines: list[str], templates: list[str], partitions: list[tuple] | None = None,
           hints: list[dict[int, str]] | None = None) -> dict[str, str]:
    """One output per original group. Reserve prior names so fallback is always safe."""
    shared = {}
    members = defaultdict(list)
    protected = defaultdict(set)
    for i, (line, template) in enumerate(zip(lines, templates, strict=True)):
        current = hints[i] if hints is not None else {}
        if template not in shared:
            shared[template] = current.copy()
        elif shared[template] != current:
            shared[template] = {k: v for k, v in shared[template].items() if current.get(k) == v}
        members[template].append(line)
        if partitions is not None:
            for pos, token, _ in partitions[i]:
                protected[template].add(pos)
                if token.endswith(("=", ":")):
                    protected[template].add(pos + 1)
    proposed = {key: _render(key, rows, protected[key], shared[key]) for key, rows in members.items()}
    counts = Counter(proposed.values())
    return {old: new if new not in members and counts[new] == 1 else old
            for old, new in proposed.items()}
