"""Measure transfer on a seeded, file-wide sample outside the selected prior cohorts."""
import argparse
import csv
import hashlib
import io
import json
import random
import zipfile
from pathlib import Path

from benchmarks.extended import read_rows
from benchmarks.loghub import MANIFEST, source
from benchmarks.timing import timed_batch
from benchmarks.unseen import checked, evaluate
from logmask_drain.drain_adapter import get_parser


def sources(small, archives, extra):
    small_text = set()
    for name, digest in json.loads(MANIFEST.read_text()).items():
        small_text.update(source(small, name, digest, False).logs)
    paths = {}
    seen = small_text.copy()
    for root, manifest in [(archives, "extended-sha256.json"), (extra, "unseen-sha256.json")]:
        for name, digest in json.loads(Path(__file__).with_name(manifest).read_text()).items():
            path = checked(root / name, digest)
            paths[path.stem] = path
            if manifest == "extended-sha256.json":
                seen.update(row["Content"] for row in read_rows(path, small_text)[0])
    # Each prior system was filtered against the same exclusions.
    excluded = seen.copy()
    for path in paths.values():
        excluded.update(row["Content"] for row in read_rows(path, seen)[0])
    return paths, small_text, seen, excluded


def reservoir(records, excluded, limit=10000, seed=42):
    """Uniform row sample without replacement, returned in original order."""
    rng = random.Random(seed)
    chosen = []
    eligible = 0
    for index, (text, label, template) in enumerate(records):
        if text in excluded:
            continue
        if not label or not template:
            raise ValueError(f"Missing label at row {index + 1}")
        eligible += 1
        if eligible <= limit:
            chosen.append((index, text, label, template))
        else:
            slot = rng.randrange(eligible)
            if slot < limit:
                chosen[slot] = (index, text, label, template)
    chosen.sort()
    # Bind both evaluations to the same sequence of positions in the pinned archive.
    positions = json.dumps([row[0] for row in chosen]).encode()
    rows = [dict(Content=text, EventId=label, EventTemplate=template)
            for _, text, label, template in chosen]
    return rows, eligible, hashlib.sha256(positions).hexdigest()


def sample(path, excluded, *, limit=10000, seed=42):
    member = f"{path.stem}/{path.stem}_full.log_structured.csv"
    with zipfile.ZipFile(path) as archive, archive.open(member) as handle:
        reader = csv.reader(io.TextIOWrapper(handle, encoding="utf-8-sig", newline=""))
        fields = next(reader)
        text, label, template = map(fields.index, ("Content", "EventId", "EventTemplate"))
        return reservoir(((r[text], r[label], r[template]) for r in reader), excluded, limit, seed)


def boundary_sample(path, excluded):
    return sample(path, excluded, limit=20000, seed=9173)


def literal_sample(path, excluded):
    return sample(path, excluded, limit=20000, seed=7411)


def field_sample(path, excluded):
    return sample(path, excluded, limit=20000, seed=31013)


def exclude_transfer(paths, excluded, select=None):
    """Remove every message seen in a previous file-wide sample, across systems."""
    if select is None:
        select = sample
    combined = excluded.copy()
    for path in paths.values():
        rows, _, _ = select(path, excluded)
        combined.update(row["Content"] for row in rows)
    return combined


def score(rows):
    if not rows:
        return {"rows": 0}
    with timed_batch():
        return evaluate(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("small", type=Path)
    parser.add_argument("archives", type=Path)
    parser.add_argument("extra", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    cohorts = parser.add_mutually_exclusive_group()
    cohorts.add_argument("--fields", action="store_true",
                         help="Exclude all three previous file-wide samples.")
    cohorts.add_argument("--literals", action="store_true",
                         help="Exclude both previous file-wide samples before selecting new messages.")
    cohorts.add_argument("--boundaries", action="store_true",
                        help="Exclude the previous file-wide sample, then take up to 20,000 new rows per archive.")
    args = parser.parse_args()
    paths, _, _, excluded = sources(args.small, args.archives, args.extra)
    select = sample
    if args.boundaries or args.literals or args.fields:
        excluded = exclude_transfer(paths, excluded)
        select = boundary_sample
    if args.literals or args.fields:
        excluded = exclude_transfer(paths, excluded, boundary_sample)
        select = literal_sample
    if args.fields:
        excluded = exclude_transfer(paths, excluded, literal_sample)
        select = field_sample
    results = {"versions": {name: get_parser(name).engine_version for name in ("anchored", "structured")},
               "systems": {}}
    for name, path in paths.items():
        rows, eligible, positions = select(path, excluded)
        scores = score(rows)
        results["systems"][name] = dict(eligible=eligible, positions_sha256=positions, **scores)
        print(name, len(rows), flush=True)
    args.out.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
