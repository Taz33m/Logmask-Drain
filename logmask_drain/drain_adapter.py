"""Drain-style parsing adapters."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from importlib import metadata
from typing import Any

from .extraction import CALL_START, SIZE_UNIT, refine
from .fields import prepare_fields
from .models import MaskedLine
from .syntax import syntax_hints
from .template_id import format_template_id, hash_template_id, normalize_template, template_hash


TOKENIZER_VERSION = "whitespace_v1"
DRAIN3_TOKENIZER_VERSION = "drain3_default_v1"
SIMPLE_DRAIN_VERSION = "0.1"


def tokenize_whitespace_v1(line: str) -> list[str]:
    return line.split()


@dataclass
class TemplateAssignment:
    template_id: str
    template_hash: str
    template: str


@dataclass
class _Cluster:
    index: int
    template_tokens: list[str]
    line_indices: list[int] = field(default_factory=list)

    def template(self) -> str:
        return normalize_template(" ".join(self.template_tokens))


class SimpleDrain:
    """Small deterministic Drain-like parser for CPU-only v0.1 use."""

    engine = "simple_drain"
    engine_version = SIMPLE_DRAIN_VERSION
    tokenizer_version = TOKENIZER_VERSION

    def __init__(self, *, similarity_threshold: float = 0.4):
        self.similarity_threshold = similarity_threshold
        self._buckets: dict[tuple, list[_Cluster]] = {}
        self._clusters: list[_Cluster] = []

    @staticmethod
    def _similarity(template_tokens: list[str], tokens: list[str]) -> float:
        if len(template_tokens) != len(tokens):
            return 0.0
        if not tokens:
            return 1.0
        matches = 0
        for left, right in zip(template_tokens, tokens):
            if left == right or left == "<*>":
                matches += 1
        return matches / len(tokens)

    @staticmethod
    def _merge(template_tokens: list[str], tokens: list[str]) -> list[str]:
        merged: list[str] = []
        for left, right in zip(template_tokens, tokens):
            if left == right:
                merged.append(left)
            elif left == "<*>":
                merged.append(left)
            else:
                merged.append("<*>")
        return merged

    @staticmethod
    def _bucket_key(tokens: list[str], partition: tuple) -> tuple:
        return len(tokens), partition

    def _best_cluster(self, tokens: list[str], candidates: list[_Cluster]) -> _Cluster | None:
        best: _Cluster | None = None
        best_score = -1.0
        for cluster in candidates:
            score = self._similarity(cluster.template_tokens, tokens)
            if score > best_score:
                best = cluster
                best_score = score
        if best is not None and best_score >= self.similarity_threshold:
            return best
        return None

    def parse_all(
        self, lines: list[str], *, template_id_mode: str = "sequential",
        partitions: list[tuple] | None = None,
    ) -> list[TemplateAssignment]:
        if partitions is not None and len(partitions) != len(lines):
            raise ValueError("Each line must have one partition key")
        if template_id_mode not in {"sequential", "hash"}:
            raise ValueError("template_id_mode must be 'sequential' or 'hash'")

        line_to_cluster: list[_Cluster] = []
        for line_index, line in enumerate(lines):
            tokens = tokenize_whitespace_v1(line)
            key = self._bucket_key(tokens, partitions[line_index] if partitions is not None else ())
            candidates = self._buckets.setdefault(key, [])
            cluster = self._best_cluster(tokens, candidates)
            if cluster is None:
                cluster = _Cluster(index=len(self._clusters) + 1, template_tokens=tokens)
                self._clusters.append(cluster)
                candidates.append(cluster)
            else:
                cluster.template_tokens = self._merge(cluster.template_tokens, tokens)
            cluster.line_indices.append(line_index)
            line_to_cluster.append(cluster)

        assignments: list[TemplateAssignment] = []
        for cluster in line_to_cluster:
            template = cluster.template()
            hash_value = template_hash(template)
            if template_id_mode == "hash":
                template_id = hash_template_id(hash_value)
            else:
                template_id = format_template_id(cluster.index)
            assignments.append(
                TemplateAssignment(
                    template_id=template_id,
                    template_hash=hash_value,
                    template=template,
                )
            )
        return assignments


_PUNCTUATION = "'[]:.,;()" + '"'
_CODE = re.compile(r"[A-Z]{3,}[0-9]*")
_CAMEL = re.compile(r"[a-zA-Z]+[a-z][A-Z][a-zA-Z]*")


_ACTION = re.compile(r"[a-z]{2,}(?:ed|ing)", re.IGNORECASE)
_TRANSITION = re.compile(r"transition(?:ed|ing|s)?", re.IGNORECASE)


_SERVICE = re.compile(r"[A-Za-z][A-Za-z0-9_.@-]{0,79}")
_PROCESS_ID = re.compile(r"pid[=:](?:[0-9]+|<VAR:PID>)[,;]?", re.I)
_LIFECYCLE = {"start", "stop", "restart", "launch", "exit", "reload", "spawn", "kill"}


def _roles(tokens: list[str]) -> tuple:
    """Keep modes and argument types distinct even after a prior wildcard merge."""
    roles = []
    for i, token in enumerate(tokens):
        # Keep the program name before a process ID. An arbitrary label
        # followed by a name (e.g. "USER: alice") is not an event identity.
        if (i == 1 and len(tokens) > 2 and tokens[0].rstrip(":").lower() in _LIFECYCLE
                and _PROCESS_ID.fullmatch(tokens[2]) and _SERVICE.fullmatch(token)
                and not re.search(r"[_.@-][0-9]+$", token)):
            roles.append((i, token))
        elif (token == "as" and i and i + 2 < len(tokens)
                and _ACTION.fullmatch(tokens[i - 1])
                and tokens[i - 1].lower() not in {"logged", "authenticated", "identified", "running"}
                and tokens[i + 2] in {"in", "on", "for", "to"}):
            # "encoded as text in ..." and "encoded as records in ...".
            mode = tokens[i + 1]
            if mode.isalpha():
                roles.append((i + 1, mode))
        elif (token == "from" and i and i + 3 < len(tokens) and tokens[i + 2] == "to"
              and _TRANSITION.fullmatch(tokens[i - 1])):
            # Preserve both states, including underscore-delimited error codes.
            # The transitions mask replaces them before this step if requested.
            roles.append((i, tokens[i + 1], tokens[i + 3]))
        elif "(" in token and (arg := CALL_START.fullmatch(token)):
            # A named role and a numeric worker ID occupy different slots.
            roles.append((i, arg[1], arg[2].isdecimal()))
    return tuple(roles)


def _different_roles(template: list[str], tokens: list[str], pos: int, left: str, right: str) -> bool:
    """Recognize contrasting actions in otherwise identical phrases."""
    if left == right:
        return False
    prev = tokens[pos - 1].lower() if template[pos - 1] == tokens[pos - 1] else ""
    following = ""
    if pos + 1 < len(tokens) and template[pos + 1] == tokens[pos + 1]:
        following = tokens[pos + 1].lower()

    # Names can vary even if both happen to look like verbs.
    if prev.rstrip(":") in {"user", "username", "account", "host", "node", "by", "for", "from"}:
        return False
    if _ACTION.fullmatch(left) and _ACTION.fullmatch(right):
        return True
    if prev == "to" and following in {"a", "an", "the"}:
        return True
    # Subjects of state transitions, e.g. "worker changed from ... to ...".
    return bool(_ACTION.fullmatch(following) and pos + 2 < len(tokens)
                and template[pos + 2] == tokens[pos + 2] and tokens[pos + 2] in {"from", "to"})


class AnchoredDrain(SimpleDrain):
    """Require positive literal evidence, even after a cluster generalizes."""

    engine = "anchored"
    engine_version = "5"

    @staticmethod
    def _bucket_key(tokens: list[str], partition: tuple) -> tuple:
        return len(tokens), partition, _roles(tokens)

    def __init__(self, *, similarity_threshold: float = 0.4):
        if not 0 < similarity_threshold <= 1:
            raise ValueError("anchored requires a similarity threshold in (0, 1]")
        super().__init__(similarity_threshold=similarity_threshold)

    def _cluster_fields(
        self, lines: list[str], template_id_mode: str, partitions: list[tuple] | None,
    ) -> tuple[list[str], list[TemplateAssignment]]:
        prepared, keys = prepare_fields(lines, partitions)
        return prepared, super().parse_all(prepared, template_id_mode=template_id_mode, partitions=keys)

    def parse_all(
        self, lines: list[str], *, template_id_mode: str = "sequential",
        partitions: list[tuple] | None = None,
    ) -> list[TemplateAssignment]:
        return self._cluster_fields(lines, template_id_mode, partitions)[1]

    @staticmethod
    def _similarity(template_tokens: list[str], tokens: list[str]) -> float:
        if len(template_tokens) != len(tokens):
            return 0.0
        if template_tokens == tokens:
            return 1.0
        matches = 0
        previous_word_changed = False
        for pos, (left, right) in enumerate(zip(template_tokens, tokens)):
            if left == right:
                # Typed masks retain a known type. A free wildcard says nothing.
                matches += left != "<*>"
                previous_word_changed = False
                continue
            # Binary units such as KiB and MiB look like camelCase codes.
            if SIZE_UNIT.fullmatch(left) and SIZE_UNIT.fullmatch(right):
                previous_word_changed = False
                continue
            # A single name can vary. Keep conflicting message heads, uppercase
            # actions and consecutive words apart. Do not interpret IDs as words.
            labels = left.endswith(":") and right.endswith(":")
            left, right = left.strip(_PUNCTUATION), right.strip(_PUNCTUATION)
            # Preserve codes such as HTTP2 and camelCase keys, but allow short
            # units (KB, MB) and opaque identifiers with interior digits to vary.
            if (_CODE.fullmatch(left) or _CAMEL.fullmatch(left)) and (
                _CODE.fullmatch(right) or _CAMEL.fullmatch(right)
            ):
                return 0.0
            if left.isalpha() and right.isalpha():
                if labels or pos == 0 or previous_word_changed:
                    return 0.0
                if _different_roles(template_tokens, tokens, pos, left, right):
                    return 0.0
                previous_word_changed = True
            else:
                previous_word_changed = False
        return matches / len(tokens)


class StructuredDrain(AnchoredDrain):
    """Batch-only refinement. Cluster first, then recover variable boundaries."""

    engine = "structured"
    engine_version = "5"

    def parse_all(
        self, lines: list[str], *, template_id_mode: str = "sequential",
        partitions: list[tuple] | None = None,
        hints: list[dict[int, str]] | None = None,
    ) -> list[TemplateAssignment]:
        lines, assignments = self._cluster_fields(lines, template_id_mode, partitions)
        rendered = refine(lines, [item.template for item in assignments], partitions, hints)
        for item in assignments:
            template = rendered[item.template]
            if template != item.template:
                item.template = template
                item.template_hash = template_hash(template)
                if template_id_mode == "hash":
                    item.template_id = hash_template_id(item.template_hash)
        return assignments


def parse_masked(parser, rows: list[MaskedLine], **options) -> list[TemplateAssignment]:
    """All engines cluster the same masked strings. Only rendering uses hints."""
    if isinstance(parser, StructuredDrain):
        options["hints"] = [syntax_hints(row) for row in rows]
    return parser.parse_all([row.masked for row in rows], **options)


@dataclass(frozen=True)
class _Drain3Components:
    template_miner: Any
    template_miner_config: Any
    version: str


def _load_drain3_components() -> _Drain3Components:
    try:
        from drain3 import TemplateMiner
        from drain3.template_miner_config import TemplateMinerConfig
    except ImportError as exc:  # pragma: no cover - exercised through get_parser
        raise ValueError(
            "engine=drain3 requires the optional dependency; install with "
            "`pip install 'logmask-drain[drain3]'`."
        ) from exc

    try:
        version = metadata.version("drain3")
    except metadata.PackageNotFoundError:
        version = "unknown"
    return _Drain3Components(
        template_miner=TemplateMiner,
        template_miner_config=TemplateMinerConfig,
        version=version,
    )


class Drain3Adapter:
    """Adapter for the optional drain3 implementation.

    Logmask applies regex masks before this adapter sees a line. Drain3's own
    numeric parametrization is disabled so mask bundles remain the explicit
    runtime boundary.
    """

    engine = "drain3"
    tokenizer_version = DRAIN3_TOKENIZER_VERSION

    def __init__(self, *, similarity_threshold: float = 0.4):
        self.similarity_threshold = similarity_threshold
        self._components = _load_drain3_components()
        self.engine_version = self._components.version

    def _make_miner(self) -> Any:
        config = self._components.template_miner_config()
        if hasattr(config, "drain_sim_th"):
            config.drain_sim_th = self.similarity_threshold
        if hasattr(config, "profiling_enabled"):
            config.profiling_enabled = False
        if hasattr(config, "parametrize_numeric_tokens"):
            config.parametrize_numeric_tokens = False
        return self._components.template_miner(config=config)

    def parse_all(self, lines: list[str], *, template_id_mode: str = "sequential") -> list[TemplateAssignment]:
        if template_id_mode not in {"sequential", "hash"}:
            raise ValueError("template_id_mode must be 'sequential' or 'hash'")

        miner = self._make_miner()
        # Drain3 returns the current snapshot, which can still change. Emit the
        # last template for every member, just as SimpleDrain does for a batch.
        members = []
        final = {}
        for line in lines:
            result = miner.add_log_message(line)
            template = normalize_template(str(result.get("template_mined") or line))
            cluster_key = result.get("cluster_id", template)
            members.append(cluster_key)
            final[cluster_key] = template

        assignments = {}
        for index, (key, template) in enumerate(final.items(), 1):
            digest = template_hash(template)
            name = hash_template_id(digest) if template_id_mode == "hash" else format_template_id(index)
            assignments[key] = TemplateAssignment(template_id=name, template_hash=digest, template=template)
        return [replace(assignments[key]) for key in members]


def get_parser(engine: str = "simple_drain", *, similarity_threshold: float = 0.4) -> SimpleDrain | Drain3Adapter:
    if engine == "structured":
        return StructuredDrain(similarity_threshold=similarity_threshold)
    if engine == "anchored":
        return AnchoredDrain(similarity_threshold=similarity_threshold)
    if engine == "drain3":
        return Drain3Adapter(similarity_threshold=similarity_threshold)
    if engine != "simple_drain":
        raise ValueError("engine must be simple_drain, anchored, structured or drain3")
    return SimpleDrain(similarity_threshold=similarity_threshold)
