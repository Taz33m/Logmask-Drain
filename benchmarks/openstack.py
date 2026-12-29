"""Run with python -m benchmarks.openstack path/to/OpenStack_2k.log_structured.csv."""
import csv
import hashlib
import io
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from logmask_drain.mask_bundle import create_mask_bundle
from logmask_drain.pipeline import parse_lines_with_diagnostics
from logmask_drain.synthesis_backends.rules import conservative_masks


def measure(rows, codes):
    groups = defaultdict(Counter)
    for row, code in zip(rows, codes, strict=True):
        groups[row.template_hash][code] += 1
    return {
        "templates": len(groups),
        "mixed_templates": sum(len(g) > 1 for g in groups.values()),
        "404s_grouped_with_2xx": sum(g["404"] for g in groups.values() if any(k.startswith("2") for k in g)),
        "lines_with_literal_status": sum(f"status: {code}" in row.template for row, code in zip(rows, codes)),
    }


def benchmark(data):
    digest = hashlib.sha256(data).hexdigest()
    if digest != "ecc88e7909777181824260e9bdacd1469bd24d55131d6fc14e9c8c17edc49ff0":
        raise ValueError("Unexpected source file. Download the pinned CSV in docs/STATUS.md")
    records = list(csv.DictReader(io.StringIO(data.decode())))
    requests = [(row["Content"], m[1]) for row in records
                if (m := re.search(r'\bstatus: (\d{3})\b', row["Content"]))]
    sample = [line for line, _ in requests[:100]]
    bundle = create_mask_bundle(conservative_masks(), sample, backend="rules")
    result = {"sha256": digest, "total": len(records), "included": len(requests),
              "statuses": Counter(code for _, code in requests)}
    for order, items in [("forward", requests), ("reverse", requests[::-1])]:
        lines, codes = zip(*items)
        result[order] = {}
        for fields in [(), ("status",)]:
            rows, _ = parse_lines_with_diagnostics(list(lines), bundle, strict_runtime=True, preserve_fields=fields)
            result[order]["protected" if fields else "default"] = measure(rows, codes)
    return result


if __name__ == "__main__":
    print(json.dumps(benchmark(Path(sys.argv[1]).read_bytes()), indent=2))
