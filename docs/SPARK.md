# When one word changes the event

> **Historical results for structured v2.** See the [latest tests of numbered names and network addresses](BOUNDARIES.md). Use [revision 02380e1](https://github.com/Taz33m/Logmask-Drain/tree/02380e1b320ac3ef72f8e87217c25f817dd297b5) to reproduce these tables. The commands below compare against your checkout.

The first Spark sample had 8,906 blocks stored as **bytes** and 63 stored as **values**. One wildcard erased that difference. Two more pairs of wildcards split each measurement into a number and a unit.

```text
Before
Block <*> stored as <*> in memory (estimated size <*> <*>, free <*> <*>)

After
Block <*> stored as bytes in memory (estimated size <*>, free <*>)
Block <*> stored as values in memory (estimated size <*>, free <*>)
```

## Try it locally

This synthetic example uses a different service and vocabulary. Run from a checkout with Logmask installed.

```sh
cat > cache.log <<'LOG'
Blob b1 encoded as text in cache (used 1 KiB, spare 0 B)
Blob b2 encoded as text in cache (used 3.5 MiB, spare 7 GiB)
Blob b3 encoded as binary in cache (used 5 KB, spare 2 KB)
Blob b4 encoded as binary in cache (used 7 MB, spare 4 MB)
LOG
logmask synthesize cache.log --backend rules --out cache.json
logmask parse cache.log --engine structured --masks cache.json --out rows.jsonl
python -c 'import json, sys; print(*sorted({json.loads(r)["template"] for r in sys.stdin}), sep="\n")' < rows.jsonl
```

Expect two templates. Each keeps the encoding and represents each measurement with one wildcard.

Anchored v3 separates representation modes in phrases like `encoded as text in` before clustering. It also distinguishes contrasting action words and numeric versus named first arguments such as `Handler(7,` and `Handler(leader,`. Structured v2 uses those same groups. It recovers record names and combines scaled quantities while retaining shared delimiters. The renderer keeps fixed units on fields such as `disk: 10 MB`. These are heuristics for English logs. Names can resemble actions, and a short batch can lack enough variation to reveal a variable.

Both engines are optional. SimpleDrain remains the default. Reparse both sides of a drift check after upgrading. A template wildcard does not create a variable span in JSONL. The masker records those separately.

## Does it transfer?

We [froze the parser](https://github.com/Taz33m/Logmask-Drain/commit/b87be6c58e0c5a2527544fa51f910633c124647d) before scoring the new sample. From 34,484,459 eligible rows across 14 [LogHub 2.0](https://zenodo.org/records/8275861) archives, we sampled **113,884 rows across 12 systems**. We excluded exact Content strings from all three prior cohorts. Each source was sampled across the whole archive, including repeats, with up to 10,000 rows per system. Linux and Proxifier were exhausted. ZooKeeper had 3,884 eligible rows.

| Structured engine | Template match by row | Equal weight per event type | Equal weight per distinct message | Exact grouping |
|---|---:|---:|---:|---:|
| v1 | 67.72% | 51.84% | 66.17% | 91.21% |
| v2 | **69.62%** | **54.22%** | **68.16%** | **93.12%** |

Each score averages systems equally. The row score requires the full EventTemplate to match after [generic placeholder and whitespace normalization](../logmask_drain/metrics.py). The other template scores change the weight of rows within each system. Exact grouping credits a row only if every member of its predicted group agrees with the entire EventId group. The parser receives Content alone. Both versions used conservative masks validated on the first 100 sampled messages and a similarity threshold of 0.4.

| Where the new parser helped | Template match v1 → v2 | Exact grouping v1 → v2 | Additional matches |
|---|---:|---:|---:|
| Spark | 84.13% → 96.59% | 90.72% → 100.00% | 1,246 |
| OpenStack | 72.57% → 82.44% | 84.65% → 97.19% | 987 |
| Mac | 11.29% → 11.69% | 86.92% → 87.95% | 40 |

The other nine systems had unchanged scores. Excluding Spark, mean template match rose from 66.23% to 67.16%. The gains concentrate in a few systems. These are familiar services with new message text. They do not establish performance on an unfamiliar service or a production stream.

[Baseline aggregates](https://github.com/Taz33m/Logmask-Drain/blob/02380e1b320ac3ef72f8e87217c25f817dd297b5/benchmarks/transfer-before.json) · [Current aggregates](https://github.com/Taz33m/Logmask-Drain/blob/02380e1b320ac3ef72f8e87217c25f817dd297b5/benchmarks/transfer-results.json) · [Order and mask checks](https://github.com/Taz33m/Logmask-Drain/blob/02380e1b320ac3ef72f8e87217c25f817dd297b5/benchmarks/challenges-results.json)

## What the headline hides

- On the fresh Spark sample, all 51 groups matched exactly, while template accuracy averaged only **50.98% by event type**. The frequent events are much easier. Dropping the two largest event types from scoring still left 6,788 correct rows out of 7,129. Reversing and shuffling the input left the Spark scores unchanged on both 10,000-row batches.
- Spark still missed 341 rows, including 294 where the parser kept quotation marks around a task identifier that the supplied label absorbs. Another 13 differ in comma spacing. These are template boundaries, even when the grouping is right.
- Across the fresh sample, 28,192 of 36,109 misses occurred inside exactly matched groups. **BGL** alone has 5,474 cases where the parser emits `generating <*>` and the label keeps `core.` before the variable. **HDFS** grouped every row correctly but matched only 62.06% of templates. A slash or port remains outside many address placeholders.
- **Mac** has the lowest template score at 11.69%. One family loses quotes inside a string mask, while another loses the unit in a duration. **HealthApp** has the lowest exact grouping at 66.45%.

## Earlier benchmarks

These are development results. The 2k orders reuse the same messages. Scores compare structured v1 with structured v2 under conservative masks.

| Dataset | Mean template match | Mean exact grouping |
|---|---:|---:|
| [LogHub 2k, 32,000 rows](https://github.com/Taz33m/Logmask-Drain/blob/02380e1b320ac3ef72f8e87217c25f817dd297b5/benchmarks/loghub-results.json) | 38.94% → 40.03% | 85.25% → 86.57% |
| Reversed | 38.95% → 40.02% | 85.17% → 86.59% |
| Shuffled, seed 42 | 38.94% → 40.01% | 85.22% → 86.58% |
| [99,221 rows](https://github.com/Taz33m/Logmask-Drain/blob/02380e1b320ac3ef72f8e87217c25f817dd297b5/benchmarks/extended-results.json) | 78.22% → 79.13% | 88.77% → 90.31% |
| [128,154 rows](https://github.com/Taz33m/Logmask-Drain/blob/02380e1b320ac3ef72f8e87217c25f817dd297b5/benchmarks/unseen-results.json) | 63.93% → 71.52% | 85.19% → 93.31% |

In the last cohort Spark improved from 5.62% to 96.35% template match, with 100% exact grouping. The earlier 2k Spark sample reached only 74.00% template match and 99.45% grouping. The change also separated OpenStack lifecycle actions. Hadoop regressed from 71.10% to 68.86% on the 128,154-row cohort and from 83.31% to 80.99% on the 99,221-row cohort.

## When states are parameters

Should `Queue transitioned from READY to FAILED` look like `Queue transitioned from READY to SENT`? Anchored and structured keep these separate by default. This matters if the first failure should appear as a new template. If the event is the transition itself, opt into state masks.

```sh
logmask sample jobs.log --mode spread --k 100 --out sample.log
logmask synthesize sample.log --backend rules --rule-mode transitions --out states.json
logmask parse jobs.log --masks states.json --engine structured --out jobs.jsonl
```

The masks target the two state names in explicit transition phrases. Both values remain available as STATE spans. Check that the validation sample includes transitions. If your policy depends on individual states, keep conservative masks.

We validated both policies on the same 100 evenly spaced messages per Hadoop batch and tested in file order. Changing the validation sample also changes which other rules are accepted, so compare columns within this table.

| Hadoop sample | Conservative grouping | Transitions grouping | Conservative template match | Transitions template match |
|---|---:|---:|---:|---:|
| 2k | 98.70% | 95.35% | 15.60% | 15.60% |
| 99,221-row cohort | 90.96% | 95.96% | 80.19% | 85.19% |
| 128,154-row cohort | 89.47% | 96.13% | 68.16% | 74.82% |
| Fresh sample | 90.13% | 96.40% | 78.28% | 84.55% |

The 2k labels distinguish state pairs. The larger labels treat the endpoints as parameters. The opt-in policy recovered 627 matches in the fresh sample, at the cost of 67 incorrectly grouped rows in the earlier 2k sample.

## Reproduce

From the checkout, follow the [2k and extended instructions](LOGHUB_RESULTS.md#reproduce) and [additional archive instructions](EXTRACTION.md#reproduce-the-additional-test) using Python 3.12 and Drain3 0.9.11. Then run the following. The last comparison uses a temporary export of the earlier parser from Git history.

```sh
python -m benchmarks.transfer ../loghub-2k ../loghub-extended ../loghub-extra --out ../current.json
diff benchmarks/transfer-results.json ../current.json
python -m benchmarks.challenges ../loghub-2k ../loghub-extended ../loghub-extra --out ../challenges.json
diff benchmarks/challenges-results.json ../challenges.json

baseline=$(mktemp -d)
git archive 92c4749bc10439e6e3f247465cc514143fd7e1fc logmask_drain benchmarks | tar -x -C "$baseline"
PYTHONPATH="$baseline:$PWD" python benchmarks/transfer.py ../loghub-2k ../loghub-extended ../loghub-extra --out ../previous.json
diff benchmarks/transfer-before.json ../previous.json
```

The [sampler](https://github.com/Taz33m/Logmask-Drain/blob/02380e1b320ac3ef72f8e87217c25f817dd297b5/benchmarks/transfer.py) uses reservoir sampling without replacement, restarts seed 42 per archive and restores file order. Compare the position checksums and archive digests to verify sample identity. The harness schedules cyclic garbage collection between batches to keep it outside the timed regex calls. A timeout still fails the run. Only aggregate measurements from filtered subsets are committed. Data by LogPAI under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
