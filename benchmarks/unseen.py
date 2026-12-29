"""Freeze the extraction comparison on the next eligible LogHub 2.0 messages."""
import argparse
import hashlib
import json
from pathlib import Path

from benchmarks.extended import read_rows
from benchmarks.extraction import balanced_accuracy, compare
from benchmarks.loghub import MANIFEST, source
from benchmarks.timing import timed_batch
from logmask_drain.drain_adapter import get_parser, parse_masked
from logmask_drain.mask_bundle import create_mask_bundle
from logmask_drain.masking import Masker
from logmask_drain.metrics import grouping_diagnostics, parsing_accuracy_generic
from logmask_drain.synthesis_backends.rules import conservative_masks


def checked(path, digest):
    with path.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != digest:
            raise ValueError(f"Unexpected archive: {path.name}")
    return path


def evaluate(rows):
    lines = [row["Content"] for row in rows]
    labels = [row["EventId"] for row in rows]
    truth = [row["EventTemplate"] for row in rows]
    masker = Masker(create_mask_bundle(conservative_masks(), lines[:100], backend="rules"))
    texts = masker.mask_lines(lines)
    if masker.timeout_count:
        raise RuntimeError("Mask timeout")
    result = {"rows": len(rows), "unique_messages": len(set(lines))}
    before = parse_masked(get_parser("anchored"), texts)
    after = parse_masked(get_parser("structured"), texts)
    result["extraction"] = compare(before, after, truth, labels)
    for name, parsed in (
        ("anchored", before), ("structured", after),
        ("simple_drain", parse_masked(get_parser("simple_drain"), texts)),
        ("drain3", parse_masked(get_parser("drain3"), texts)),
    ):
        templates = [row.template for row in parsed]
        counts = grouping_diagnostics([r.template_hash for r in parsed], labels)
        result[name] = {
            **counts, "GA": counts["exact_rows"] / len(lines),
            "PA": parsing_accuracy_generic(templates, truth),
            "PA_event": balanced_accuracy(templates, truth, labels),
            "PA_message": balanced_accuracy(templates, truth, lines),
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("small", type=Path)
    parser.add_argument("archives", type=Path)
    parser.add_argument("extra", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    seen = set()
    for name, digest in json.loads(MANIFEST.read_text()).items():
        seen.update(source(args.small, name, digest, False).logs)
    paths = []
    excluded = seen.copy()
    existing = Path(__file__).with_name("extended-sha256.json")
    for name, digest in json.loads(existing.read_text()).items():
        path = checked(args.archives / name, digest)
        earlier, _ = read_rows(path, seen)
        excluded.update(row["Content"] for row in earlier)
        paths.append((path, "later"))
    for name, digest in json.loads(Path(__file__).with_name("unseen-sha256.json").read_text()).items():
        paths.append((checked(args.extra / name, digest), "additional"))
    results = {}
    for path, cohort in paths:
        rows, skipped = read_rows(path, excluded)
        with timed_batch():
            result = evaluate(rows) if rows else {"rows": 0}
        results[path.stem] = {"cohort": cohort, "excluded_before_cutoff": skipped, **result}
        print(path.stem, len(rows), *(round(result[k]["PA"] * 100, 2) for k in ("anchored", "structured") if rows), flush=True)
    args.out.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
