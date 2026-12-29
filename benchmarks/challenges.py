"""Stress-test input order, dominant events, and competing state label conventions."""
import argparse
import json
import random
from collections import Counter
from pathlib import Path

from benchmarks.extended import read_rows
from benchmarks.loghub import MANIFEST, source
from benchmarks.transfer import (
    boundary_sample, exclude_transfer, field_sample, literal_sample, sample, sources, timed_batch,
)
from logmask_drain.drain_adapter import get_parser, parse_masked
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
    return masked, sum(any(v.type == "STATE" for v in r.variables) for r in masked)


def stress(rows, *, comparison=None, engine="structured"):
    lines = [r["Content"] for r in rows]
    events = [r["EventId"] for r in rows]
    truth = [normalize_generic_template(r["EventTemplate"]) for r in rows]
    # Use the same two labels for scoring every ordering. Never train on these IDs.
    top = {label for label, _ in Counter(events).most_common(2)}
    result = {}
    modes = ["conservative"]
    if comparison:
        modes.append(comparison)
    for mode in modes:
        with timed_batch():
            texts, states = batches(lines, mode, spread=comparison is not None)
        order = list(range(len(texts)))
        shuffled = order.copy()
        random.Random(42).shuffle(shuffled)
        for key, indices in [("original", order), ("reverse", order[::-1]), ("shuffle42", shuffled)]:
            parsed = parse_masked(get_parser(engine), [texts[i] for i in indices])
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


def small_rows(root, system):
    name, digest = next((n, d) for n, d in json.loads(MANIFEST.read_text()).items()
                        if Path(n).parts[0] == system)
    data = source(root, name, digest, False)
    return [dict(Content=x, EventId=y, EventTemplate=z)
            for x, y, z in zip(data.logs, data.clusters, data.templates, strict=True)]


def compare_modes(rows):
    # A full cross separates the effect of masking from the rendering engine.
    return {engine: stress(rows, comparison="components", engine=engine)
            for engine in ("anchored", "structured")}


def boundary_checks(root, paths, prior, excluded):
    fresh = exclude_transfer(paths, excluded)
    results = {}
    for name in ("BGL", "HDFS", "Zookeeper", "Thunderbird"):
        results[name + "_2k"] = compare_modes(small_rows(root, name))
        results[name + "_earlier"] = compare_modes(read_rows(paths[name], prior)[0])
        if name in ("BGL", "HDFS"):
            batch = boundary_sample(paths[name], fresh)[0]
            results[name + "_fresh"] = compare_modes(batch)
            results[name + "_head"] = stress(batch)
    # Follow-up on the split numeric series observed in the fresh sample.
    results["HealthApp_fresh"] = stress(boundary_sample(paths["HealthApp"], fresh)[0], comparison="series")
    return results


def literal_checks(paths, excluded):
    previous = exclude_transfer(paths, excluded)
    # The second file-wide sample exhausted Mac. Keep it separate.
    results = {"Mac_replay": stress(boundary_sample(paths["Mac"], previous)[0])}
    fresh = exclude_transfer(paths, previous, boundary_sample)
    for name in ("Thunderbird", "OpenStack", "OpenSSH", "HealthApp"):
        batch = literal_sample(paths[name], fresh)[0]
        results[name + "_fresh"] = stress(batch)
        if name == "HealthApp":
            results["HealthApp_series"] = stress(batch, comparison="series")
    return results


def window_scores(rows, width):
    """Restart masking and clustering at each batch boundary, in sampled file order."""
    if width <= 0:
        raise ValueError("Expected a positive batch size")
    matched = exact = batches_imperfect = 0
    with timed_batch():
        for start in range(0, len(rows), width):
            part = rows[start:start + width]
            masked, _ = batches([r["Content"] for r in part], "conservative", spread=False)
            predictions = parse_masked(get_parser("structured"), masked)
            counts = grouping_diagnostics([r.template_hash for r in predictions],
                                          [r["EventId"] for r in part])
            correct = sum(normalize_generic_template(r.template) == normalize_generic_template(label["EventTemplate"])
                          for r, label in zip(predictions, part, strict=True))
            matched += correct
            exact += counts["exact_rows"]
            batches_imperfect += correct < len(part)
    return {"rows": len(rows), "matched": matched, "exact_rows": exact,
            "batches": (len(rows) + width - 1) // width, "batches_with_misses": batches_imperfect}


def field_checks(paths, excluded):
    for select in (sample, boundary_sample, literal_sample):
        excluded = exclude_transfer(paths, excluded, select)
    results = {}
    for name in ("HealthApp", "OpenSSH", "Thunderbird"):
        rows, _, positions = field_sample(paths[name], excluded)
        results[name] = {
            "positions_sha256": positions, "head": stress(rows),
            "windows": {str(width): window_scores(rows, width) for width in (100, 500, 1000)},
        }
        if name == "HealthApp":
            results[name]["spread"] = stress(rows, comparison="series")
    return results


def confirmation_checks(paths, excluded):
    """Independent messages reserved after diagnosing small-batch failures."""
    for select in (sample, boundary_sample, literal_sample, field_sample):
        excluded = exclude_transfer(paths, excluded, select)
    results = {}
    for name in ("OpenSSH", "Thunderbird"):
        rows, eligible, positions = sample(paths[name], excluded, limit=10000, seed=92843)
        results[name] = {
            "eligible": eligible, "positions_sha256": positions,
            "windows": {str(width): window_scores(rows, width) for width in (100, 500, 1000, 10000)},
        }
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("small", type=Path)
    parser.add_argument("archives", type=Path)
    parser.add_argument("extra", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--confirm", action="store_true",
                         help="Check small batches on separate OpenSSH and Thunderbird messages.")
    options.add_argument("--fields", action="store_true",
                         help="Check the fourth sample across input orders and numeric series policies.")
    options.add_argument("--literals", action="store_true",
                         help="Test ordering and frequent-event sensitivity on the third file-wide sample.")
    options.add_argument("--boundaries", action="store_true",
                        help="Compare whole values with component masks and anchored grouping.")
    args = parser.parse_args()
    paths, small, previous, excluded = sources(args.small, args.archives, args.extra)
    if args.confirm or args.fields or args.boundaries or args.literals:
        if args.confirm:
            results = confirmation_checks(paths, excluded)
        elif args.fields:
            results = field_checks(paths, excluded)
        elif args.literals:
            results = literal_checks(paths, excluded)
        else:
            results = boundary_checks(args.small, paths, previous, excluded)
        args.out.write_text(json.dumps(results, indent=2) + "\n")
        return
    hadoop = small_rows(args.small, "Hadoop")
    results = {"Hadoop_2k": stress(hadoop, comparison="transitions"),
               "Hadoop_extended": stress(read_rows(paths["Hadoop"], small)[0], comparison="transitions")}
    for name in ("Hadoop", "Spark"):
        for key, rows in [("earlier", read_rows(paths[name], previous)[0]),
                          ("transfer", sample(paths[name], excluded)[0])]:
            results[f"{name}_{key}"] = stress(rows, comparison="transitions" if name == "Hadoop" else None)
    args.out.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
