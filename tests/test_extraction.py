from itertools import permutations

import pytest
from typer.testing import CliRunner

from logmask_drain.cli import app
from logmask_drain.drain_adapter import get_parser
from logmask_drain.io import load_json, load_parsed_jsonl
from logmask_drain.mask_bundle import create_mask_bundle
from logmask_drain.pipeline import parse_lines
from logmask_drain.template_id import hash_template_id, template_hash


def templates(lines):
    return [a.template for a in get_parser("structured").parse_all(lines)]


@pytest.mark.parametrize("lines, expected", [
    (["boot (command 87)", "boot (command 129)"], "boot (command <*>)"),
    (["task started (v1).", "task started (v2)."], "task started (<*>)."),
    (["collect cpu=31,mem=50", "collect cpu=83,mem=61"], "collect cpu=<*>,mem=<*>"),
    (["stage values 13(45);", "stage values 18(29);"], "stage values <*>(<*>);"),
    (["read value page:13;", "read value page:14;"], "read value page:<*>;"),
    (["stream bytes (2 KB) sent", "stream bytes (3 MiB) sent"], "stream bytes (<*>) sent"),
    (['client "PUT /abc HTTP/1.1"', 'client "PUT /def HTTP/1.1"'], 'client "PUT <*> <*>"'),
    (["start worker account=abc123", "start worker account=abc456"], "start worker account=<*>"),
    (["start worker left=123", "start worker right=456"], "start worker <*>"),
    (["start worker id=1,", "start worker id=2;"], "start worker <*>"),
])
def test_shared_syntax_only(lines, expected):
    for order in permutations(lines):
        assert templates(list(order)) == [expected] * len(lines)


def test_colliding_proposals_and_occupied_names_are_reserved():
    lines = ["GET host1.example:8080", "POST host2.example:8080"]
    assert templates(lines) == ["GET <*>", "POST <*>"]
    # Neither a different original group nor a competing proposal may be stolen.
    for rows in (["12345", "54321"], ["12345", "<*>"]):
        assert templates(rows) == rows


def test_protected_fields_have_priority_and_hashes_describe_rendered_text():
    lines = [f"job ready id={i} code=200 retries=2" for i in (15, 23)]
    bundle = create_mask_bundle([], lines, backend="rules")
    rows = parse_lines(lines, bundle, engine="structured", preserve_fields=("code",), template_id_mode="hash")
    for row in rows:
        assert row.template == "job ready id=<*> code=200 retries=<*>"
        assert row.template_hash == template_hash(row.template)
        assert row.template_id == hash_template_id(row.template_hash)
    separated = ["job ready code: 12345", "job ready code: 23456"]
    assert [r.template for r in parse_lines(separated, bundle, engine="structured",
                                            preserve_fields=("code",))] == separated


def test_cli_preserves_typed_masks_and_records_policy(tmp_path):
    runner = CliRunner()
    logs, bundle, out = [tmp_path / name for name in ("sample", "bundle.json", "rows")]
    logs.write_text("work ip=192.0.2.1 cost=11\nwork ip=192.0.2.2 cost=22\n")
    assert runner.invoke(app, ["synthesize", str(logs), "--out", str(bundle)]).exit_code == 0
    result = runner.invoke(app, ["parse", str(logs), "--engine", "structured", "--masks",
                                 str(bundle), "--out", str(out)])
    assert result.exit_code == 0, result.output
    for row in load_parsed_jsonl(out):
        assert row.parser.engine == "structured"
        assert row.template == "work ip=<VAR:IP> cost=<*>"
        assert row.variables[0].type == "IP"
    methods = "structured_raw,builtin_structured,bundle_structured"
    result = runner.invoke(app, ["benchmark-loghub-matrix", "--structured",
                                 "tests/fixtures/loghub/structured.csv", "--methods", methods,
                                 "--masks", str(bundle), "--out", str(out)])
    assert result.exit_code == 0, result.output
    assert all(m["status"] == "passed" for m in load_json(out)["methods"])
