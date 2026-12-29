# Which service started?

Two services start on the same host. One starts 4,205 times, the other just 25. A single wildcard hid that distinction when we ran the v3 parser on a fresh Thunderbird sample.

Try a synthetic example in a temporary directory with Logmask installed from this checkout.

```sh
cat > service.log <<'LOG'
START: proxy pid=14012 from=192.0.2.1
START: proxy pid=14684 from=192.0.2.2
START: indexer pid=14521 from=192.0.2.3
'upload': waited 10 ms
'export': waited 13 ms
LOG
logmask synthesize service.log --backend rules --out masks.json
logmask parse service.log --masks masks.json --engine structured --strict-runtime --out events.jsonl
python -c 'import json, collections; print(collections.Counter(json.loads(line)["template"] for line in open("events.jsonl")))'
```

| Count | Structured v4 output |
| ---: | --- |
| 2 | `START: proxy pid=<VAR:PID> from=<VAR:IP>` |
| 1 | `START: indexer pid=<VAR:PID> from=<VAR:IP>` |
| 2 | `'<VAR:QUOTED_STRING>': waited <VAR:DURATION> ms` |

Anchored and structured v4 distinguish a program name between a lifecycle verb and an explicit process ID. Arbitrary labels and numbered worker suffixes such as `job-12` do not trigger this rule. Variable program names can still cause excess groups.

Structured also recovers shared syntax. For example, `10 ms` is still one duration span in JSONL. Only the template gains the unit. The renderer uses the mask positions and a limited vocabulary of units, quote marks before a colon and punctuation after paths. It drops a hint when any group member disagrees. Numbered bracket labels and dated filenames use the masked text. A proposed template that collides with another group's name falls back to its original spelling. Direct calls with only masked strings lack the span information needed for hints.

SimpleDrain remains the default. Reparse both sides of a drift comparison after upgrading. The group assignments and template hashes can change.

## Fresh messages

We [froze the parser](https://github.com/Taz33m/Logmask-Drain/commit/a38bf707e0a1df4e497a1893364cf4a23ccc6872) before scoring the new version. All eight systems had appeared before. We excluded exact message text from all five earlier samples across every system. Of 26,838,286 eligible rows, we sampled 20,000 per remaining system. Repeats within a sample count. No Mac messages remained.

| Metric | v3 | v4 |
| --- | ---: | ---: |
| Exact template, 160,000 rows | 78.63% | **82.49%** |
| Equal weight per distinct message within each system | 78.44% | 82.40% |
| Equal weight per event type within each system | 52.54% | 54.84% |
| Exact group membership | 89.21% | 91.85% |

A match requires the entire template to agree after whitespace and placeholder normalization. A correct group has exactly the labeled members. Each system counts equally. All parsers use the same conservative masks validated on the first 100 messages. Labels enter scoring only.

- **Thunderbird** gained 5,013 matches, from 50.04% to 75.105%. Separating rsync and tftp recovered all 4,230 rows in the merged group. Exact grouping rose from 14,871 to 19,101 rows. Removing the two most frequent labels from scoring still leaves a gain of 808 matches, from 1,877 to 2,685 of 7,664. The parser still misses parentheses around hostnames and fixed interface names. Weighting all 195 events equally gives just **24.37%**.
- **OpenStack** gained 1,168 matches, from 81.015% to 86.855%. Four operations kept the word `seconds` after elapsed times. All four gains survive excluding the two most common labels.
- **BGL, Hadoop, HDFS, HealthApp, OpenSSH and Spark** had unchanged template and grouping scores. The template match counts for Thunderbird and OpenStack also held under reversal and a seeded shuffle.

[Previous parser](https://github.com/Taz33m/Logmask-Drain/blob/6b933eeb4cae9ac08b3f80080442441464b39dec/benchmarks/literals-before.json) · [Current parser](https://github.com/Taz33m/Logmask-Drain/blob/6b933eeb4cae9ac08b3f80080442441464b39dec/benchmarks/literals-results.json) · [Ordering and follow-up tests](https://github.com/Taz33m/Logmask-Drain/blob/6b933eeb4cae9ac08b3f80080442441464b39dec/benchmarks/literals-checks.json)

## Earlier samples

These samples informed development. The table uses file order and conservative masks. The first two columns of scores are means over systems. A dash means that system had no rows in the sample.

| Rows | Mean v3 | Mean v4 | Mac v3 → v4 | Thunderbird v3 → v4 |
| --- | ---: | ---: | ---: | ---: |
| [32,000](https://github.com/Taz33m/Logmask-Drain/blob/6b933eeb4cae9ac08b3f80080442441464b39dec/benchmarks/loghub-results.json) | 42.42% | 45.38% | 23.85 → 28.35% | 19.65 → 60.60% |
| [99,221](https://github.com/Taz33m/Logmask-Drain/blob/6b933eeb4cae9ac08b3f80080442441464b39dec/benchmarks/extended-results.json) | 79.15% | 82.40% | 17.70 → 44.51% | — |
| [128,154](https://github.com/Taz33m/Logmask-Drain/blob/6b933eeb4cae9ac08b3f80080442441464b39dec/benchmarks/unseen-results.json) | 79.39% | 81.59% | 18.90 → 39.54% | 33.16 → 35.04% |
| [113,884](https://github.com/Taz33m/Logmask-Drain/blob/6b933eeb4cae9ac08b3f80080442441464b39dec/benchmarks/transfer-results.json) | 77.48% | 81.96% | 11.69 → 47.54% | 32.36 → 45.00% |
| [182,554](https://github.com/Taz33m/Logmask-Drain/blob/6b933eeb4cae9ac08b3f80080442441464b39dec/benchmarks/boundaries-results.json) | 73.95% | 80.02% | 12.41 → 50.37% | 48.175 → 71.26% |

On the last **14,005 Mac rows**, 2,346 matches came from restoring quotes and 1,614 from retaining seconds. The other 1,356 gains occurred outside those two dominant labels. Reversing and shuffling preserved 7,054 matches, though shuffling changed exact grouping from 12,681 to 12,699 rows. Mac labels sometimes treat a dated filename as one value and sometimes separate the date. Keeping the date boundary still misses 461 rows of one event.

The five earlier samples gained 23,502 matches in total, including improvements on Spark and Linux. [Prior v3 results](https://github.com/Taz33m/Logmask-Drain/tree/0ad4c46a147c5314f50e4c3af4445de331d73a26/benchmarks) provide the comparison.

## Where it still breaks

Of 28,018 fresh template misses, 15,201 already had exactly the right group.

1. **HealthApp** had 9,052 misses. One series of step counts fragmented into 4,406 groups. In a follow-up with evenly spaced mask validation, `--rule-mode series` recovered those 4,406 matches and raised exact grouping from 60.33% to 82.36%. Another 3,461 misses came from records with varying numbers of fields. The main scores above use conservative masks throughout.
2. **Hadoop** had 6,402 misses. Preserving seconds alone leaves 1,652 lease messages with extra brackets. Some labels also treat transition endpoints as variables. [Choose whether to retain states](SPARK.md#when-states-are-parameters).
3. **OpenSSH** grouped 19,996 rows correctly. A repeated authentication message retained a fixed username where the reference expects a parameter, accounting for 3,805 of 3,821 misses. A correct group does not guarantee that sensitive values have been removed.

## Reproduce

Use commit `6b933ee` for the historical v4 results. The same commands on main reproduce the [v5 regression runs](FIELDS.md#regression-runs).

Use Python 3.12 and Drain3 0.9.11. Follow the [dataset setup](LOGHUB_RESULTS.md#reproduce) and [additional archive instructions](EXTRACTION.md#reproduce-the-additional-test). Run from the repository root with Git history available.

```sh
set -- ../loghub-2k ../loghub-extended ../loghub-extra
python -m benchmarks.transfer "$@" --literals --out ../current.json
diff benchmarks/literals-results.json ../current.json
python -m benchmarks.challenges "$@" --literals --out ../checks.json
diff benchmarks/literals-checks.json ../checks.json

baseline=$(mktemp -d)
git archive 0ad4c46a147c5314f50e4c3af4445de331d73a26 logmask_drain benchmarks | tar -x -C "$baseline"
PYTHONPATH="$baseline:$PWD" python benchmarks/transfer.py "$@" --literals --out ../previous.json
diff benchmarks/literals-before.json ../previous.json
```

The [sampler](https://github.com/Taz33m/Logmask-Drain/blob/6b933eeb4cae9ac08b3f80080442441464b39dec/benchmarks/transfer.py) checks file hashes, rebuilds the two earlier file-wide samples with seeds 42 and 9173, then samples with seed 7411 without replacement and restores file order. Both versions must agree on eligible counts and position digests. Each run verifies identical group membership between anchored and structured. Only aggregates from filtered subsets of [LogPAI LogHub 2.0](https://zenodo.org/records/8275861), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), are included.
