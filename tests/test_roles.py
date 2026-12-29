from itertools import permutations

import pytest
from typer.testing import CliRunner

from logmask_drain.cli import app
from logmask_drain.drain_adapter import get_parser
from logmask_drain.io import load_parsed_jsonl
from logmask_drain.mask_bundle import create_mask_bundle
from logmask_drain.pipeline import parse_lines
from logmask_drain.reporting import drift_report
from logmask_drain.synthesis_backends.rules import get_rule_masks
from logmask_drain.template_id import hash_template_id, template_hash


def render(lines):
    return [row.template for row in get_parser("structured").parse_all(lines)]


def test_modes_survive_a_rare_event_and_intervening_ids():
    lines = [
        "Blob b1 encoded as text in cache (used 1 KiB, spare 0 B)",
        "Blob b2 encoded as text in cache (used 3.5 MiB, spare 7 GiB)",
        "Blob b3 encoded as binary in cache (used 5 KB, spare 2 KB)",
        "Blob b4 encoded as fmt9 in cache (used 8 KB, spare 2 KB)",
    ]
    for batch in permutations(lines):
        for line, template in zip(batch, render(list(batch)), strict=True):
            assert f"as {line.split()[4]} in cache (used <*>, spare <*>)" in template
    many = [lines[0]] * 500 + lines[1:3]
    assert len(set(render(many))) == 2


@pytest.mark.parametrize("pair", [
    ("VM Started on rack", "VM Stopped on rack"),
    ("task to open the door", "task to close the door"),
    ("event Queue changed to busy", "event Cache changed to busy"),
    ("worker copied from HTTP to disk", "worker copied from HTTPS to disk"),
])
def test_single_word_actions_remain_distinct(pair):
    assert render(list(pair)) == list(pair)


@pytest.mark.parametrize("pair", [
    ("job for alfred done", "job for sterling done"),
    ("logged in as alice from lobby", "logged in as bob from lobby"),
    ("authenticated as alice on host", "authenticated as bob on host"),
    ("job status bytes=10 done", "job status bytes=20 done"),
])
def test_names_and_parameter_values_can_still_vary(pair):
    assert len(set(render(list(pair)))) == 1


def test_size_boundaries_preserve_units_when_they_label_a_field():
    assert render(["total disk: 12 MB", "total disk: 15 MB"]) == ["total disk: <*> MB"] * 2
    assert render(["load size 15 KB, ok", "load size 84 MB, ok"]) == ["load size <*>, ok"] * 2
    assert render(["load size 12 bytes read", "load size 14 bytes read"]) == ["load size <*> bytes read"] * 2
    # Mismatched punctuation, unit types or an already masked value must not
    # fabricate a common measurement boundary.
    for value in ("14 MB;", "14 sec,", "<VAR:COUNT> KB,"):
        assert render(["load size 12 KB, ok", f"load size {value} ok"])[0] != "load size <*>, ok"


def test_named_and_numbered_arguments_and_record_names():
    lines = ["notify Handler(7, host)", "notify Handler(12, host)", "notify Handler(leader, host)"]
    for batch in permutations(lines):
        assert render(list(batch)) == [
            line if "leader" in line else "notify Handler(<*>, host)" for line in batch
        ]
    assert render(["stop p.Worker{one}", "stop p.Worker{two}"]) == ["stop p.Worker{<*>}"] * 2
    assert render(["stop p.Worker{one}", "stop p.Other{two}"]) == ["stop <*>"] * 2


def test_protected_field_and_drift_compatibility():
    lines = [f"cache key{i} saved as text in pool (free 8 GB) status={s}"
             for i, s in enumerate((200, 200, 500))]
    bundle = create_mask_bundle([], lines, backend="rules")
    rows = parse_lines(lines, bundle, engine="structured", template_id_mode="hash",
                       preserve_fields=("status",))
    assert rows[0].template == rows[1].template != rows[2].template
    for row in rows:
        assert row.template.endswith("(free <*>) " + row.raw.split()[-1])
        assert row.template_id == hash_template_id(template_hash(row.template))
    for engine, version in (("anchored", "2"), ("structured", "1")):
        current = parse_lines(lines, bundle, engine=engine)
        previous = [r.model_copy(deep=True) for r in current]
        for r in previous:
            r.parser.engine_version = version
        assert "parser_or_masks_changed" in drift_report(previous, current)["comparison_warnings"]


def test_endpoints_are_preserved_unless_requested(tmp_path):
    lines = ["id1 Queue transitioned from WAITING to SEND_ERROR",
             "id2 Queue transitioned from WAITING to SEND_OK",
             "id3 Task transitioned from WAITING to SEND_OK"]
    assert len(set(render(lines))) == 3
    logs, masks, output = (tmp_path / x for x in ("logs", "masks.json", "out.jsonl"))
    logs.write_text("\n".join(lines))
    runner = CliRunner()
    result = runner.invoke(app, ["synthesize", str(logs), "--rule-mode", "transitions",
                                 "--out", str(masks)])
    assert result.exit_code == 0, result.output
    result = runner.invoke(app, ["parse", str(logs), "--engine", "structured",
                                 "--masks", str(masks), "--out", str(output)])
    assert result.exit_code == 0, result.output
    rows = load_parsed_jsonl(output)
    assert rows[0].template == rows[1].template != rows[2].template
    assert [x.value for x in rows[0].variables] == ["WAITING", "SEND_ERROR"]
    assert all(x.type == "STATE" for x in rows[0].variables)
    bundle = create_mask_bundle(get_rule_masks("transitions"), lines, backend="rules")
    unrelated = ["copy from HTTP to HTTPS", "transition from HOST to site.example"]
    assert [r.masked for r in parse_lines(unrelated, bundle)] == unrelated
