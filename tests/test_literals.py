"""Examples independent of the systems used to develop the parser."""
from itertools import permutations

import pytest

from logmask_drain.drain_adapter import get_parser
from logmask_drain.mask_bundle import create_mask_bundle
from logmask_drain.masking import Masker
from logmask_drain.pipeline import parse_lines
from logmask_drain.syntax import syntax_hints
from logmask_drain.synthesis_backends.rules import conservative_masks


def parse(lines, engine="structured", **options):
    bundle = create_mask_bundle(conservative_masks(), lines, backend="rules")
    return parse_lines(lines, bundle, engine=engine, **options)


@pytest.mark.parametrize("engine", ["anchored", "structured"])
def test_services_have_distinct_lifecycles_even_when_interleaved(engine):
    lines = ["RELOAD: proxy pid=98732 from=192.0.2.12",
             "RELOAD: proxy pid=89123 from=192.0.2.13",
             "RELOAD: indexer pid=89124 from=192.0.2.14"]
    for order in permutations(lines):
        hashes = {r.raw: r.template_hash for r in parse(list(order), engine)}
        assert hashes[lines[0]] == hashes[lines[1]] != hashes[lines[2]]


@pytest.mark.parametrize("pattern,values", [
    ("USER: {} pid=14000 on host", ("alice", "bob")),
    ("START: {} request=80 on host", ("alice", "bob")),
    ("STOP: {} pid=unknown on host", ("alice", "bob")),
    ("launch {} pid=14000 on host", ("job-12", "job-99")),
])
def test_labels_and_instance_numbers_are_not_services(pattern, values):
    assert len({r.template_hash for r in parse([pattern.format(x) for x in values])}) == 1


@pytest.mark.parametrize("values, expected", [
    (("worker[paused]", "worker[running]"), "worker[<*>]"),
    (("io||pool[41]", "io||pool[12]"), "io||pool[<*>]"),
    (("[North_A7]", "[North_B2]"), "[North_<*>]"),
    (("[North_A7]", "[North_Admin]"), "[<*>]"),
    (("[North_A7]", "[South_B2]"), "[<*>]"),
    (("[2026-03-20]-check.csv,", "[2026-03-21]-stats.tsv,"), "[<*>]-<*>,"),
    (("ref=<one@localhost>,", "ref=<two@localhost>,"), "ref=<*>,"),
    (("slot[open]", "slot[open]"), "slot[open]"),
])
def test_variable_field_syntax(values, expected):
    for pair in permutations(values):
        rows = get_parser("structured").parse_all(["read " + v for v in pair])
        assert [r.template for r in rows] == ["read " + expected] * 2


def test_decorations_leave_mask_spans_and_protected_fields_untouched():
    logs = ["'private text': waited 3 ms at /tmp/private, status=ok",
            "'other message': waited 14 ms at /home/test, status=ok"]
    opts = dict(preserve_fields=("status",))
    for a, b in zip(parse(logs, "anchored", **opts), parse(logs, **opts), strict=True):
        assert a.masked == b.masked == a.template
        assert a.variables == b.variables
        assert b.template == "'<VAR:QUOTED_STRING>': waited <VAR:DURATION> ms at <VAR:PATH>, status=ok"


@pytest.mark.parametrize("logs, expected", [
    (["delay 2 ms", "delay 1 seconds", "delay 2 ms"], "delay <VAR:DURATION>"),
    (["delay 2ms", "delay 5ms"], "delay <VAR:DURATION>"),
    (["say 'hello'", 'say "bye"'], "say <VAR:QUOTED_STRING>"),
    (["'hello': retry", '"bye": retry'], "<VAR:QUOTED_STRING>: retry"),
    (["use /var/data,", "use /opt/data"], "use <VAR:PATH>"),
    (["<VAR:DURATION> 7 ms"], "<VAR:DURATION> <VAR:DURATION> ms"),
])
def test_only_unanimous_hints_from_actual_spans(logs, expected):
    for order in (logs, logs[::-1]):
        assert {r.template for r in parse(order)} == {expected}


def test_nonstandard_replacement_cannot_retarget_a_hint():
    lines = ["wait 9 ms <VAR:DURATION>"]
    row = Masker(create_mask_bundle(conservative_masks(), lines, backend="rules")).mask_lines(lines)[0]
    row.masked = row.masked.replace("<VAR:DURATION>", "?", 1)
    assert syntax_hints(row) == {}
