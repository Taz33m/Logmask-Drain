from itertools import permutations

import pytest
from typer.testing import CliRunner

from logmask_drain.cli import app
from logmask_drain.io import load_parsed_jsonl
from logmask_drain.mask_bundle import create_mask_bundle
from logmask_drain.pipeline import parse_lines
from logmask_drain.synthesis_backends.rules import aggressive_masks, conservative_masks


LINES = ["INFO user=alice path=/v1/orders status=200",
         "INFO user=bob path=/v1/orders status=200",
         "INFO user=alice path=/v1/orders status=500"]


@pytest.fixture
def bundle():
    return create_mask_bundle(conservative_masks(), LINES, backend="rules")


def test_original_example_and_all_permutations(bundle):
    assert len({x.template_hash for x in parse_lines(LINES, bundle)}) == 1
    for order in permutations(LINES):
        rows = parse_lines(list(order), bundle, preserve_fields=("status",), similarity_threshold=0)
        assert len({x.template_hash for x in rows}) == 2
        for row in rows:
            assert row.template == "INFO user=<VAR:USERNAME> path=<VAR:PATH> " + row.raw.split()[-1]
            assert row.parser.preserve_fields == ["status"]


def test_multiple_fields_and_positions(bundle):
    logs = ["POST status: 200 region=us", "POST status: 200 region=eu",
            "POST status: 404 region=eu", "POST region=eu status: 404"]
    rows = parse_lines(logs, bundle, preserve_fields=("region", "status"), similarity_threshold=0)
    assert [r.template for r in rows] == logs


@pytest.mark.parametrize("line", ["no field", "xstatus=503", "status= ", "status=200 status=500",
                                  "status=<*>", 'status="200"', "status=200,"])
def test_unclear_field_fails_without_echoing_content(bundle, line):
    with pytest.raises(ValueError, match="Line 2") as error:
        parse_lines([LINES[0], "PRIVATE " + line], bundle, preserve_fields=("status",))
    assert "PRIVATE" not in str(error.value)


def test_incompatible_configuration_is_explicit(bundle):
    aggressive = create_mask_bundle(aggressive_masks(), LINES, backend="rules")
    with pytest.raises(ValueError, match="unmasked"):
        parse_lines(LINES, aggressive, preserve_fields=("status",))
    with pytest.raises(ValueError, match="simple_drain"):
        parse_lines(LINES, bundle, engine="drain3", preserve_fields=("status",))
    with pytest.raises(ValueError, match="Invalid field"):
        parse_lines(LINES, bundle, preserve_fields=(".*",))


def test_real_cli_repeated_options_and_atomic_failure(tmp_path):
    src, masks, out = [tmp_path / n for n in ("input", "masks.json", "out.jsonl")]
    src.write_text("\n".join(line + " method=GET" for line in LINES))
    runner = CliRunner()
    assert runner.invoke(app, ["synthesize", str(src), "--out", str(masks)]).exit_code == 0
    args = ["parse", str(src), "--masks", str(masks), "--out", str(out),
            "--preserve-field", "status", "--preserve-field", "method"]
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    rows = load_parsed_jsonl(out)
    assert len({r.template_hash for r in rows}) == 2
    assert rows[0].parser.preserve_fields == ["method", "status"]
    previous = out.read_bytes()
    src.write_text("status=404")
    assert runner.invoke(app, args).exit_code != 0
    assert out.read_bytes() == previous


def test_equal_counts_can_hide_a_replacement_and_unsafe_comparisons_do_not_pass(tmp_path, bundle):
    import json
    from logmask_drain.io import write_jsonl

    def batch(codes):
        return parse_lines([f"PRIVATE status={c}" for c in codes], bundle, preserve_fields=("status",))

    old, new = tmp_path / "old", tmp_path / "new"
    write_jsonl(old, batch([200, 404, 404]))
    runner = CliRunner()
    args = ["drift", str(old), str(new), "--fail-on-new"]
    write_jsonl(new, batch([200, 200, 404]))
    assert runner.invoke(app, args).exit_code == 0
    rows = batch([200, 500, 500])
    write_jsonl(new, rows)
    result = runner.invoke(app, args)
    assert result.exit_code == 1
    assert "PRIVATE" not in result.stdout
    report = json.loads(result.stdout)
    assert report["removed_template_count"] == report["new_template_count"] == 1
    assert report["top_new_templates"] == [{"template_hash": rows[1].template_hash, "count": 2, "first_row": 2}]
    for invalid in ([], parse_lines(LINES, bundle)):
        write_jsonl(new, invalid)
        assert runner.invoke(app, args).exit_code == 2
    rows[0].parser.runtime_timeout_count = 1
    write_jsonl(new, rows)
    assert runner.invoke(app, args).exit_code == 2


def test_unprotected_jsonl_keeps_legacy_schema(bundle):
    from logmask_drain.models import ParsedLine

    data = parse_lines(LINES, bundle)[0].model_dump(mode="json")
    assert "preserve_fields" not in data["parser"]
    assert ParsedLine.model_validate(data).parser.preserve_fields == []
