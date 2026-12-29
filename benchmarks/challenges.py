"""Stress-test input order, dominant events, and competing state label conventions."""
import argparse
import json
import random
from collections import Counter
from pathlib import Path

from benchmarks.extended import read_rows
from benchmarks.loghub import MANIFEST, source
from benchmarks.transfer import sample, sources
from logmask_drain.drain_adapter import get_parser
from logmask_drain.mask_bundle import create_mask_bundle
from logmask_drain.masking import Masker
from logmask_drain.metrics import grouping_diagnostics, normalize_generic_template
from logmask_drain.sampling import sample_lines
from logmask_drain.synthesis_backends.rules import get_rule_masks


def batches(lines, mode, spread):
    validation = sample_lines(lines, k=100, mode="spread") if spread else lines[:100]
    masker = Masker(create_mask_bundle(get_rule_masks(mode), validation, backend="rules"))
    masked = masker.mask_lines(lines)
    if masker.timeout_count:
        raise RuntimeError("Mask timeout")
    return [r.masked for r in masked], sum(any(v.type == "STATE" for v in r.variables) for r in masked)


def stress(rows, *, transitions=False):
    lines = [r["Content"] for r in rows]
    events = [r["EventId"] for r in rows]
    truth = [normalize_generic_template(r["EventTemplate"]) for r in rows]
    # Use the same two labels for scoring every ordering. Never train on these IDs.
    top = {label for label, _ in Counter(events).most_common(2)}
    result = {}
    for mode in (["conservative", "transitions"] if transitions else ["conservative"]):
        texts, states = batches(lines, mode, spread=transitions)
        order = list(range(len(texts)))
        shuffled = order.copy()
        random.Random(42).shuffle(shuffled)
        for key, indices in [("original", order), ("reverse", order[::-1]), ("shuffle42", shuffled)]:
            parsed = get_parser("structured").parse_all([texts[i] for i in indices])
            counts = grouping_diagnostics([r.template_hash for r in parsed], [events[i] for i in indices])
            matches = [normalize_generic_template(row.template) == truth[i]
                       for i, row in zip(indices, parsed, strict=True)]
            rest = [hit for i, hit in zip(indices, matches, strict=True) if events[i] not in top]
            result[mode + "_" + key] = {
                "rows": len(lines), "state_rows": states,
                "exact_rows": counts["exact_rows"], "matched": sum(matches),
                "other_rows": len(rest), "other_matched": sum(rest),
            }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("small", type=Path)
    parser.add_argument("archives", type=Path)
    parser.add_argument("extra", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    paths, small, previous, excluded = sources(args.small, args.archives, args.extra)
    name, digest = next((n, d) for n, d in json.loads(MANIFEST.read_text()).items()
                        if Path(n).parts[0] == "Hadoop")
    data = source(args.small, name, digest, False)
    hadoop = [dict(Content=x, EventId=y, EventTemplate=z)
              for x, y, z in zip(data.logs, data.clusters, data.templates, strict=True)]
    results = {"Hadoop_2k": stress(hadoop, transitions=True),
               "Hadoop_extended": stress(read_rows(paths["Hadoop"], small)[0], transitions=True)}
    for name in ("Hadoop", "Spark"):
        for key, rows in [("earlier", read_rows(paths[name], previous)[0]),
                          ("transfer", sample(paths[name], excluded)[0])]:
            results[f"{name}_{key}"] = stress(rows, transitions=name == "Hadoop")
    args.out.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
