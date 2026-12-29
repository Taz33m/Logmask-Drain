"""Generate browser fixtures with the real Python parser, never a browser imitation."""
import json
from pathlib import Path

from logmask_drain.mask_bundle import create_mask_bundle
from logmask_drain.pipeline import parse_lines_with_diagnostics
from logmask_drain.reporting import drift_report
from logmask_drain.synthesis_backends.rules import conservative_masks


def data():
    batches = {}
    for index, name in enumerate(("before", "replacement", "noise", "spike")):
        lines = []
        for i in range(48):
            status = 200
            if i in {8, 21, 34, 44} or (name == "spike" and (i % 3 == 0 or i == 47)):
                status = 500 if name == "replacement" else 404
            n = index * 48 + i
            lines.append(f"INFO user=demo{n} request_id=req-{n:06} ip=192.0.2.{n+1} path=/orders status={status}")
        batches[name] = lines
    bundle = create_mask_bundle(conservative_masks(), batches["before"], backend="rules")
    output = {}
    for mode, fields in (("default", ()), ("protected", ("status",))):
        parsed = {name: parse_lines_with_diagnostics(lines, bundle, preserve_fields=fields, strict_runtime=True)[0]
                  for name, lines in batches.items()}
        output[mode] = {}
        for name, rows in parsed.items():
            report = drift_report(parsed["before"], rows)
            assert not report["comparison_warnings"]
            output[mode][name] = {
                "rows": [[r.raw, r.masked, r.template] for r in rows],
                "new": report["new_template_count"],
                "removed": report["removed_template_count"],
                "affected": report["new_template_lines"],
                "first": next((t["first_row"] for t in report["top_new_templates"]), None),
            }
    return output


if __name__ == "__main__":
    Path(__file__).with_name("data.js").write_text("const batches=" + json.dumps(data(), separators=(",", ":")) + ";\n")
