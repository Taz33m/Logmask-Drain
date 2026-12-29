import random
from pathlib import Path

import pytest
from typer.testing import CliRunner

from logmask_drain.cli import app
from logmask_drain.drain_adapter import get_parser
from logmask_drain.io import load_json
from logmask_drain.mask_bundle import create_mask_bundle
from logmask_drain.metrics import grouping_diagnostics
from logmask_drain.pipeline import parse_lines


def groups(lines, engine="anchored"):
    return [a.template for a in get_parser(engine).parse_all(lines)]


def test_wildcards_cannot_erase_all_remaining_evidence():
    lines = ["task 11 23", "task 11 24", "task 12 25", "idle 41 42"]
    assert groups(lines, "simple_drain") == ["<*> <*> <*>"] * 4
    assert groups(lines) == ["task 11 <*>", "task 11 <*>", lines[2], lines[3]]


@pytest.mark.parametrize("left,right", [
    ("Failed login for guest", "Accepted login for guest"),
    ('<VAR:IP> "POST /path request', '<VAR:IP> "GET /path request'),
    ("agent job stored in cache", "agent job copied to cache"),
])
def test_conflicting_anchors(left, right):
    assert groups([left, right]) == [left, right]


def test_mask_types_and_protected_fields_compose():
    lines = ["task job " + x for x in ["id1 status=200", "id2 status=200", "id1 status=500"]]
    bundle = create_mask_bundle([], lines, backend="rules")
    rows = parse_lines(lines, bundle, engine="anchored", preserve_fields=("status",))
    assert rows[0].template == rows[1].template == "task job <*> status=200"
    assert rows[2].template.endswith("status=500")
    assert rows[0].parser.engine == "anchored"
    with pytest.raises(ValueError):
        get_parser("anchored", similarity_threshold=0)


def test_counts_agree_with_independent_membership_sets():
    rng = random.Random(123)
    for n in range(60):
        pred, gold = [[rng.randrange(7) for _ in range(n)] for _ in range(2)]
        counts = grouping_diagnostics(pred, gold)
        correct, mixed, fragmented = [], [], []
        for i in range(n):
            p = {j for j in range(n) if pred[j] == pred[i]}
            g = {j for j in range(n) if gold[j] == gold[i]}
            if p == g:
                correct.append(gold[i])
            if p - g:
                mixed.append(i)
            if g - p:
                fragmented.append(i)
        assert counts["exact_rows"] == len(correct)
        assert counts["exact_groups"] == len(set(correct))
        assert counts["merged_rows"] == len(mixed)
        assert counts["split_rows"] == len(fragmented)
        assert counts["both_rows"] == len(set(mixed) & set(fragmented))


def test_loghub_cli_exposes_diagnostics(tmp_path):
    out = tmp_path / "report.json"
    fixture = Path(__file__).parent / "fixtures/loghub/structured.csv"
    result = CliRunner().invoke(app, ["benchmark-loghub-matrix", "--structured", str(fixture),
                                     "--methods", "anchored_raw,builtin_anchored", "--out", str(out)])
    assert result.exit_code == 0, result.output
    for row in load_json(out)["methods"]:
        assert row["parser_engine"] == "anchored"
        assert row["grouping"]["true_groups"] > 0


def test_optional_sizes_and_protocol_labels():
    from logmask_drain.synthesis_backends.rules import get_rule_masks

    lines = [
        "proxy open through node HTTPS", "proxy open through node SOCKS5",
        "proxy close, 4 bytes sent, 0 bytes received",
        "proxy close, 4096 bytes (4 KiB) sent, 0 bytes received",
    ]
    for mode in ("telemetry", "series"):
        bundle = create_mask_bundle(get_rule_masks(mode), lines, backend="rules")
        rows = parse_lines(lines, bundle, engine="anchored")
        assert rows[0].template != rows[1].template
        assert (rows[2].template == rows[3].template) == (mode == "telemetry")


def test_series_masks_leave_standalone_status_and_labels_intact():
    from logmask_drain.masking import Masker
    from logmask_drain.synthesis_backends.rules import series_masks

    masker = Masker(series_masks())
    for sep in ["##", "|", ","]:
        line = f"status=503 queue=1{sep}2{sep}3"
        assert masker.mask_line(line).masked == "status=503 queue=<VAR:SERIES>"
    assert masker.mask_line("queue:1700000000000 2 -1 0").masked == "queue:<VAR:SERIES>"
    assert masker.mask_line("queue=1,2 note=3").masked == "queue=1,2 note=3"
    assert len(set(groups(["panel brightnessIn =38", "panel brightnessOut =38"]))) == 2
    assert len(set(groups(["metric memory: 10", "metric disk: 10"]))) == 2


def test_spread_reaches_late_formats():
    from logmask_drain.sampling import sample_lines

    logs = [str(i) for i in range(11)]
    assert sample_lines(logs, k=3, mode="spread") == ["0", "5", "10"]
    assert sample_lines(logs, k=1, mode="spread") == ["5"]
    assert sample_lines(logs, k=0, mode="spread") == []
    assert sample_lines(logs, k=50, mode="spread") == logs


def test_archive_excludes_seen_messages_before_capping(tmp_path):
    import zipfile
    from benchmarks.extended import read_rows

    path = tmp_path / "Example.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("Example/Example_full.log_structured.csv",
                         "Content,EventId,EventTemplate\nseen,A,x\nfresh,A,x\nfresh,A,x\nother,B,y\n")
    rows, excluded = read_rows(path, {"seen"}, limit=2)
    assert excluded == 1
    assert [r["Content"] for r in rows] == ["fresh", "fresh"]
