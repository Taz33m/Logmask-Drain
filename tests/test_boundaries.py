from itertools import permutations

import pytest
from typer.testing import CliRunner

from logmask_drain.cli import app
from logmask_drain.drain_adapter import get_parser
from logmask_drain.io import load_parsed_jsonl
from logmask_drain.mask_bundle import create_mask_bundle
from logmask_drain.masking import Masker
from logmask_drain.pipeline import parse_lines
from logmask_drain.reporting import drift_report
from logmask_drain.synthesis_backends.rules import component_masks, conservative_masks
from logmask_drain.template_id import hash_template_id, template_hash


def render(lines):
    return [r.template for r in get_parser("structured").parse_all(lines)]


@pytest.mark.parametrize("left,right,expected", [
    ("shard.02", "shard.31", "shard.<*>"),
    ("page-cache.4,", "page-cache.5,", "page-cache.<*>,"),
    ("shard.12", "part.12", "<*>"),
    ("shard.12", "shard.zip", "<*>"),
    ("build.2.14", "build.2.15", "<*>"),
    ("account=alice.02", "account=alice.03", "account=<*>"),
    ("user.1", "user.1", "user.1"),
    ("faults........0", "faults........0", "faults........<*>"),
    ("[job][lib.c:42]close", "[job][lib.c:43]close", "[job][<*>]close"),
    ("[lib.c:42]:", "[lib.c:42]:", "[lib.c:42]:"),
    ("[task][/src/mod.cc:42]run", "[task][/src/mod.cc:42]run", "[task][<*>]run"),
])
def test_only_recover_shared_delimiters(left, right, expected):
    for pair in permutations([left, right]):
        assert render(["write " + v for v in pair]) == ["write " + expected] * 2


@pytest.mark.parametrize("value,expected", [
    ("/<VAR:IP>", "<*>"),
    ("/<VAR:IP>:8042", "<*>"),
    ("worker.example/<VAR:IP>:8042.", "<*>."),
    ("<VAR:IP>:443:Accepted", "<*>:Accepted"),
    ("/192.0.2.1:", "<*>:"),
    ("[2001:db8::1]:8080,", "<*>,"),
    ("peer=/[<VAR:IP>]:65535;", "peer=<*>;"),
    ("<VAR:IP>", "<VAR:IP>"),
    ("peer=<VAR:IP>", "peer=<VAR:IP>"),
    ("/<VAR:IP>:<VAR:PORT>", "/<VAR:IP>:<VAR:PORT>"),
    ("/<VAR:IP>:65536", "/<VAR:IP>:65536"),
    ("192.0.2.999:443", "192.0.2.999:443"),
    ("<VAR:IP>:65536", "<VAR:IP>:65536"),
    ("/var/2025/report", "/var/2025/report"),
    ("https://<VAR:IP>:8443/x", "https://<VAR:IP>:8443/x"),
])
def test_socket_edges(value, expected):
    assert render(["sent to " + value]) == ["sent to " + expected]


def test_different_ports_keep_the_following_action_only_if_unanimous():
    assert render(["peer /<VAR:IP>:80:Read", "peer /<VAR:IP>:81:Read"]) == ["peer <*>:Read"] * 2
    assert render(["peer /<VAR:IP>:80:Read", "peer /<VAR:IP>:81:Write"]) == ["peer <*>"] * 2


def test_collisions_do_not_merge_two_original_templates():
    lines = ["from /<VAR:IP>", "from /<VAR:IP>:80"]
    parsed = get_parser("structured", similarity_threshold=1).parse_all(lines)
    assert [r.template for r in parsed] == lines


def test_protected_fields_spans_and_hashes_survive_rendering():
    lines = ["fetch page.1 from /192.0.2.1:443 status=ok.1",
             "fetch page.2 from /192.0.2.2:443 status=ok.1"]
    bundle = create_mask_bundle(conservative_masks(), lines, backend="rules")
    rows = parse_lines(lines, bundle, engine="structured", template_id_mode="hash",
                       preserve_fields=("status",))
    for row in rows:
        assert row.template == "fetch page.<*> from <*> status=ok.1"
        assert row.template_id == hash_template_id(template_hash(row.template))
        assert [v.type for v in row.variables] == ["IP"]
        assert row.parser.engine_version == "3"
    old = [r.model_copy(deep=True) for r in rows]
    for row in old:
        row.parser.engine_version = "2"
    assert "parser_or_masks_changed" in drift_report(old, rows)["comparison_warnings"]


def test_component_preset_cli_and_exact_span_offsets(tmp_path):
    logs, bundle, result = [tmp_path / x for x in ("logs", "masks", "results")]
    logs.write_text("fetch cache.42 from /192.0.2.1:80 into /tmp/a/page-33.log\n"
                    "fetch cache.53 from /192.0.2.2:65535 into /tmp/b/page-74.log\n")
    runner = CliRunner()
    for cmd in [["synthesize", str(logs), "--rule-mode", "components", "--out", str(bundle)],
                ["parse", str(logs), "--masks", str(bundle), "--engine", "anchored",
                 "--strict-runtime", "--out", str(result)]]:
        r = runner.invoke(app, cmd)
        assert r.exit_code == 0, r.output
    rows = load_parsed_jsonl(result)
    assert len(rows) == 2
    for row in rows:
        assert row.template == ("fetch cache.<VAR:NUMBER> from /<VAR:IP>:<VAR:PORT> "
                                "into /<VAR:PATH>/page-<VAR:NUMBER>.log")
        assert [v.type for v in row.variables] == ["NUMBER", "IP", "PORT", "PATH", "NUMBER"]
        for var in row.variables:
            assert row.raw[var.start:var.end] == var.value


def test_components_are_opt_in_and_do_not_capture_invalid_ports():
    m = Masker(component_masks())
    assert m.mask_line("report.7 [mod.c:42]").masked == "report.<VAR:NUMBER> [<VAR:LOCATION>]"
    assert m.mask_line("ip 192.0.2.1:65536").masked == "ip <VAR:IP>:65536"
    assert m.mask_line("ip 192.0.2.1:443x").masked == "ip <VAR:IP>:443x"
    assert m.mask_line("file /tmp/plain.txt").masked == "file <VAR:PATH>"
    r = m.mask_line("file /tmp/data/blk_-123456789012345678")
    assert r.masked == "file /<VAR:PATH>/blk_<VAR:BLOCK_ID>"
    assert r.variables[-1].value == "-123456789012345678"
    assert Masker(conservative_masks()).mask_line("report.7 blk_-44").masked == "report.7 <VAR:BLOCK_ID>"
