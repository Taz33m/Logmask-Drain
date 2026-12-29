"""Reproduce the public LogHub-2k comparison. No downloads unless explicitly requested."""
import argparse
import hashlib
import json
import random
from pathlib import Path
from urllib.request import urlopen

from logmask_drain.datasets import load_loghub_structured_csv
from benchmarks.timing import timed_batch
from logmask_drain.drain_adapter import get_parser, parse_masked
from benchmarks.extraction import compare
from logmask_drain.mask_bundle import create_mask_bundle
from logmask_drain.masking import Masker
from logmask_drain.metrics import grouping_diagnostics, parsing_accuracy_generic
from logmask_drain.synthesis_backends.rules import conservative_masks, telemetry_masks

REVISION = "dd61d0952749ee7963bde24220d1be5ede023033"
DEVELOPMENT = "Apache BGL Hadoop HDFS Linux OpenSSH OpenStack Spark".split()
MANIFEST = Path(__file__).with_name("loghub-sha256.json")


def source(root, name, digest, download):
    path = root / name
    if download and not path.exists():
        with urlopen(f"https://raw.githubusercontent.com/logpai/loghub/{REVISION}/{name}", timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Download hash mismatch: {name}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected file: {name}")
    return load_loghub_structured_csv(path)


def evaluate(dataset):
    lines = dataset.logs
    if len(lines) != 2000 or not all(dataset.clusters) or not all(dataset.templates):
        raise ValueError("Incomplete LogHub labels")
    bundle = create_mask_bundle(conservative_masks(), lines[:100], backend="rules")
    masker = Masker(bundle)
    masked = masker.mask_lines(lines)
    if masker.timeout_count:
        raise RuntimeError("Mask timeout")
    extra = Masker(create_mask_bundle(telemetry_masks(), lines[:100], backend="rules"))
    telemetry = extra.mask_lines(lines)
    if extra.timeout_count:
        raise RuntimeError("Telemetry mask timeout")
    shuffled = list(range(len(lines)))
    random.Random(42).shuffle(shuffled)
    result = {}
    for order, indices in [("original", range(len(lines))), ("reverse", range(len(lines)-1, -1, -1)),
                           ("shuffle42", shuffled)]:
        scores = {}
        baseline = {}
        labels = [dataset.clusters[i] for i in indices]
        truth = [dataset.templates[i] for i in indices]
        for engine in ("simple_drain", "anchored", "structured", "drain3"):
            for mode, batch in (("raw", lines), ("masked", masked), ("telemetry", telemetry)):
                parser = get_parser(engine)
                ordered = [batch[i] for i in indices]
                parsed = parser.parse_all(ordered) if mode == "raw" else parse_masked(parser, ordered)
                templates = [row.template for row in parsed]
                counts = grouping_diagnostics([row.template_hash for row in parsed], labels)
                scores[engine + "_" + mode] = {
                    **counts,
                    "GA": counts["exact_rows"] / len(lines),
                    "FGA": 2 * counts["exact_groups"] / (counts["true_groups"] + counts["predicted_groups"]),
                    "PA": parsing_accuracy_generic(templates, truth),
                }
                if engine == "anchored":
                    baseline[mode] = parsed
                elif engine == "structured":
                    scores[engine + "_" + mode]["extraction"] = compare(baseline[mode], parsed, truth, labels)
        result[order] = scores
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    results = {}
    for name, digest in json.loads(MANIFEST.read_text()).items():
        dataset = source(args.directory, name, digest, args.download)
        system = Path(name).parts[0]
        with timed_batch():
            scores = evaluate(dataset)
        split = "development" if system in DEVELOPMENT else "holdout"
        results[system] = {"split": split, **scores}
        print(system, split, *(round(s["GA"] * 100, 2) for s in scores["original"].values()), flush=True)
    args.out.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
