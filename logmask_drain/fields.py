"""Recognize field positions before similarity matching on masked text."""

from __future__ import annotations

import re
from collections import defaultdict

_KEY = re.compile(r"[a-zA-Z_][\w.-]*")
_NUMBER = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
_CHANNEL = re.compile(r"[A-Z][A-Z0-9_]+")
# Match the complete role, including the endpoint, even inside a syslog repeat.
# A verb and 'for' alone do not establish that the next word is an account.
_AUTH = re.compile(
    r"\b(?P<outcome>Accepted|Failed) "
    r"(?P<method>password|publickey|none|hostbased|keyboard-interactive(?:/pam)?|gssapi-with-mic) for "
    r"(?P<invalid>invalid user )?(?P<account>[^\s=]+)"
    r" from [^\s=]+ port (?:[0-9]+|<VAR:PORT>)(?=\s|\]|$)", re.IGNORECASE,
)
_REPEAT = re.compile(r"(message repeated )[0-9]+(?= times?: )", re.IGNORECASE)


def _numeric_record(token: str) -> str | None:
    """A comma can separate components of a value or start the next named field."""
    if token.count("=") < 2 or token.count(",") < token.count("="):
        return None
    fields = []
    for part in token.split(","):
        key, sep, value = part.partition("=")
        if sep:
            if not _KEY.fullmatch(key):
                return None
            fields.append(key + "=<*>")
        elif fields:
            value = part
        else:
            return None
        if value != "null" and not _NUMBER.fullmatch(value):
            return None
    return ",".join(fields)


def _series(line: str) -> str | None:
    """One named series with at least three elements and a uniform delimiter."""
    key, _, value = line.partition("=")
    if not _KEY.fullmatch(key):
        return None
    for separator in ("##", "|", ","):
        if value.count(separator) >= 2 and all(_NUMBER.fullmatch(x) for x in value.split(separator)):
            return key
    return None


def prepare_fields(lines: list[str], partitions: list[tuple] | None) -> tuple[list[str], list[tuple]]:
    """Keep real mask spans intact. Only clustering and rendering see these slots."""
    if partitions is not None and len(partitions) != len(lines):
        raise ValueError("Each line must have one partition key")
    prepared = lines.copy()
    keys = partitions.copy() if partitions is not None else [()] * len(lines)
    vectors = defaultdict(list)
    for i, line in enumerate(lines):
        if "=" in line and (key := _series(line.strip())):
            if not keys[i]:
                prepared[i] = key + "=<*>"
                keys[i] = ("series", key)
        elif not keys[i] and line.count("=") >= 2 and "," in line:
            words = line.split()
            layout = _numeric_record(words[-1])
            if layout:
                words[-1] = layout
                if len(words) >= 2 and re.fullmatch(r"=[0-9]+,", words[-2]):
                    words[-2] = "=<*>,"
                prepared[i] = " ".join(words)
                keys[i] = ("record", layout)
        elif ":" in line and line.lstrip()[:1].isupper():
            words = line.split()
            if (not keys[i] and len(words) >= 5 and words[1] == ":" and _CHANNEL.fullmatch(words[0])
                    and all(_NUMBER.fullmatch(word) for word in words[2:])):
                vectors[words[0]].append((i, words[2:]))
        if " port " in line.lower() and (auth := _AUTH.search(prepared[i])):
            # Token count stays fixed, so later protected fields keep their positions.
            if keys[i]:
                position = len(line[:auth.start("account")].split())
                if any(position == pos or (position == pos + 1 and token.endswith(":"))
                       for pos, token, _ in keys[i]):
                    continue
            prepared[i] = prepared[i][:auth.start("account")] + "<*>" + prepared[i][auth.end("account"):]
            keys[i] = (keys[i], "auth", auth["outcome"], auth["method"], bool(auth["invalid"]))

        if line[:8].lower() == "message ":
            prepared[i] = _REPEAT.sub(r"\1<*>", prepared[i], count=1)

    for channel, members in vectors.items():
        # Preserve a fixed tuple or a single counter. Two changing
        # positions provide evidence for treating the numeric payload as a series.
        reference = max((values for _, values in members), key=len)
        changing = {j for _, values in members for j, (a, b) in enumerate(zip(reference, values)) if a != b}
        if len(changing) >= 2:
            for i, _ in members:
                prepared[i] = channel + " : <*>"
                keys[i] = ("vector", channel)
    return prepared, keys
