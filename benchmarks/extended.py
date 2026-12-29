"""Score unseen message text from the ten ZIP files under 9 MB in LogHub-2.0."""
import argparse
import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path

from benchmarks.loghub import MANIFEST, source
from benchmarks.timing import timed_batch
from logmask_drain.drain_adapter import get_parser, parse_masked
from benchmarks.extraction import compare
from logmask_drain.mask_bundle import create_mask_bundle
from logmask_drain.masking import Masker
from logmask_drain.metrics import grouping_diagnostics, parsing_accuracy_generic
from logmask_drain.sampling import sample_lines
from logmask_drain.synthesis_backends.rules import conservative_masks, series_masks, telemetry_masks


def read_rows(path, seen, limit=10000):
    rows = []
    excluded = 0
    member = f"{path.stem}/{path.stem}_full.log_structured.csv"
    with zipfile.ZipFile(path) as archive, archive.open(member) as handle:
        for row in csv.DictReader(io.TextIOWrapper(handle, encoding="utf-8-sig", newline="")):
            if row["Content"] in seen:
                excluded += 1
                continue
            if not row["EventId"] or not row["EventTemplate"]:
                raise ValueError(f"Missing label in {path}")
            rows.append(row)
            if len(rows) == limit:
                break
    return rows, excluded


def evaluate(path, seen):
    rows, excluded = read_rows(path, seen)
    if not rows:
        raise ValueError(f"No unseen messages in {path}")
    lines = [row["Content"] for row in rows]
    labels = [row["EventId"] for row in rows]
    truth = [row["EventTemplate"] for row in rows]
    result = {"rows": len(rows), "unique_messages": len(set(lines)), "excluded_before_cutoff": excluded}
    spread = sample_lines(lines, k=100, mode="spread")
    for mode, rules, sample in [
        ("masked", conservative_masks, lines[:100]), ("telemetry", telemetry_masks, lines[:100]),
        ("series", series_masks, lines[:100]), ("spread", series_masks, spread),
    ]:
        masker = Masker(create_mask_bundle(rules(), sample, backend="rules"))
        texts = masker.mask_lines(lines)
        if masker.timeout_count:
            raise RuntimeError("Mask timeout")
        for engine in ("simple_drain", "anchored", "structured", "drain3"):
            parsed = parse_masked(get_parser(engine), texts)
            counts = grouping_diagnostics([row.template_hash for row in parsed], labels)
            result[engine + "_" + mode] = {
                **counts,
                "GA": counts["exact_rows"] / len(lines),
                "FGA": 2 * counts["exact_groups"] / (counts["predicted_groups"] + counts["true_groups"]),
                "PA": parsing_accuracy_generic([row.template for row in parsed], truth),
            }
            if engine == "anchored":
                baseline = parsed
            elif engine == "structured":
                result[engine + "_" + mode]["extraction"] = compare(baseline, parsed, truth, labels)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("small", type=Path)
    parser.add_argument("archives", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    seen = set()
    for name, digest in json.loads(MANIFEST.read_text()).items():
        seen.update(source(args.small, name, digest, False).logs)
    results = {}
    manifest = Path(__file__).with_name("extended-sha256.json")
    for name, digest in json.loads(manifest.read_text()).items():
        path = args.archives / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected file: {name}")
        with timed_batch():
            result = evaluate(path, seen)
        print(path.stem, result["rows"], *(round(v["GA"]*100, 2) for v in result.values() if isinstance(v, dict)), flush=True)
        results[path.stem] = result
    args.out.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
