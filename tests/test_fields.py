"""Field structure must work without corpus names or labeled examples."""
from itertools import permutations

import pytest

from logmask_drain.drain_adapter import get_parser
from logmask_drain.mask_bundle import create_mask_bundle
from logmask_drain.pipeline import parse_lines
from logmask_drain.synthesis_backends.rules import conservative_masks
from logmask_drain.template_id import hash_template_id


def render(lines, engine="structured"):
    return [row.template for row in get_parser(engine).parse_all(lines)]


@pytest.mark.parametrize("engine", ["anchored", "structured"])
@pytest.mark.parametrize("separator", ["##", "|", ","])
def test_named_series_change_length_without_erasing_the_channel(engine, separator):
    lines = ["sensor." + key + "=" + separator.join(values)
             for key, values in [("x", ["-1", "2", "3.5"]), ("y", ["7", "8", "9"]),
                                 ("x", ["3", "4", "5", "6"])]]
    for order in permutations(lines):
        assert render(list(order), engine) == [s.split("=")[0] + "=<*>" for s in order]


@pytest.mark.parametrize("value", ["code=403", "code=3,4", "code=1,2|3", "code=1,2,no",
                                   "code=3,,4", "code=1|2|3|", "version=2.3.4"])
def test_non_series(value):
    assert render([value]) == [value]


def test_multiple_numeric_columns_must_vary_and_text_must_stay_distinct():
    lines = ["WATTS : 3 2 1", "WATTS : 3 5 6 1", "WATTS : 3 5 6", "WATTS : offline"]
    for order in permutations(lines):
        assert render(list(order)) == [s if "offline" in s else "WATTS : <*>" for s in order]
    assert render(["QUEUE : 1 2 3", "QUEUE : 1 2 4"]) == ["QUEUE : 1 2 <*>"] * 2
    assert render(["QUEUE : 1 2 3"]) == ["QUEUE : 1 2 3"]


def test_nested_numeric_components_require_agreement():
    lines = ["range =12, low=2,4.5,high=null", "range =13, low=3,-9.2,high=8"]
    assert render(lines) == ["range =<*>, low=<*>,high=<*>"] * 2
    other = render([lines[0], lines[1].replace("high=", "max=")])
    assert "high=" in other[0] and "max=" in other[1]


@pytest.mark.parametrize("engine", ["anchored", "structured"])
def test_authentication_outcome_and_method_survive_a_shared_wrapper(engine):
    def event(outcome, method, name):
        return f"message repeated 4 times: [ {outcome} {method} for {name} from host port 22 ]"

    lines = [event("Failed", "publickey", "svc"), event("Failed", "publickey", "#34#"),
             event("Accepted", "publickey", "svc"), event("Failed", "none", "svc")]
    for order in permutations(lines):
        results = dict(zip(order, render(list(order), engine)))
        assert results[lines[0]] == results[lines[1]] == event("Failed", "publickey", "<*>").replace("4", "<*>")
        assert len(set(results.values())) == 3


@pytest.mark.parametrize("line", ["Accepted order for store from vendor port 443",
                                  "Failed password for batch from queue",
                                  "Failed password for status=error from host port 22"])
def test_non_accounts(line):
    assert render([line]) == [line]


def test_protected_field_and_mask_provenance():
    lines = ["Failed password for invalid user service from 192.0.2.1 port 22 status=401",
             "Failed password for invalid user service from 192.0.2.2 port 22 status=403"]
    bundle = create_mask_bundle(conservative_masks(), lines, backend="rules")
    for row in parse_lines(lines, bundle, engine="structured", preserve_fields=("status",), template_id_mode="hash"):
        assert row.template.endswith(row.raw[-10:])
        assert "invalid user <*>" in row.template
        assert row.template_id == hash_template_id(row.template_hash)
        assert "service" in row.masked
        assert [v.type for v in row.variables] == ["IP"]
    assert parse_lines(["Failed password for tag:blue from host port 22"], bundle,
                       engine="structured", preserve_fields=("tag",))[0].template.startswith("Failed password for tag:blue")


def test_default_keeps_series_literal_and_strict_clustering_is_consistent():
    lines = ["WATTS : 1 2 3", "WATTS : 4 5 6"]
    assert render(["temp=1|2|3"], "simple_drain") == ["temp=1|2|3"]
    items = get_parser("structured", similarity_threshold=1).parse_all(lines)
    assert len({item.template_id for item in items}) == 1


@pytest.mark.parametrize("value,slot", [
    ("::ffff:<VAR:IP>", "<*>"),
    ("::FFFF:192.0.2.7", "<*>"),
    ("::ffff:c000:0207", "<*>"),
    ("::ffff:999.0.2.7", "::ffff:999.0.2.7"),
    ("::ffff:unknown", "::ffff:unknown"),
    ("::ffff:<VAR:ID>", "::ffff:<VAR:ID>"),
    ("2001:db8::1234", "2001:db8::1234"),
])
def test_mapped_address_is_one_slot_in_unrelated_messages(value, slot):
    assert render(["worker received from " + value]) == ["worker received from " + slot]


def test_fixed_mapped_peer_does_not_require_a_second_account_or_host():
    line = "Accepted publickey for agent from ::ffff:192.0.2.7 port 2048 ssh2"
    bundle = create_mask_bundle(conservative_masks(), [line], backend="rules")
    row = parse_lines([line], bundle, engine="structured")[0]
    assert row.template == "Accepted publickey for <*> from <*> port <*> ssh2"
    assert row.masked.endswith("::ffff:<VAR:IP> port 2048 ssh2")
