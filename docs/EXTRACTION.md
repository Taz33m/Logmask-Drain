# What belongs inside a wildcard?

> **Historical results for anchored v2 and structured v1.** See the [Spark analysis](SPARK.md) and [latest rerun](BOUNDARIES.md). The commands below compare output with the JSON in your checkout. To reproduce the tables on this page, use [revision 92c4749](https://github.com/Taz33m/Logmask-Drain/tree/92c4749bc10439e6e3f247465cc514143fd7e1fc).

Two messages can be grouped perfectly and still produce a useless template. Try this from a checkout with Logmask installed.

```sh
printf '%s\n' 'collect cpu=31,mem=50' 'collect cpu=83,mem=61' > readings.log
logmask synthesize readings.log --backend rules --out readings.json
for engine in anchored structured
do
  logmask parse readings.log --masks readings.json --engine "$engine" --out "$engine.jsonl"
  python -c 'import json, sys; print(json.loads(sys.stdin.readline())["template"])' < "$engine.jsonl"
done
```

The anchored engine gives both rows the template `collect <*>`. The structured engine gives both rows `collect cpu=<*>,mem=<*>`. Now a reader can see which measurements the line contains.

## How much transfers?

We [froze the extractor](https://github.com/Taz33m/Logmask-Drain/commit/37da25985c33445add20f1969726f56d0604ef00) before scoring 128,154 additional rows from [LogHub 2.0](https://zenodo.org/records/8275861). We excluded every exact message text from both earlier benchmarks. **37,056 previously wrong rows now match the supplied template and 1,340 lost a match.** A two-way mapping between old and new template hashes verified that no groups merged or split, even where both engines got the grouping wrong.

Each percentage below averages the 13 systems equally. A match requires the entire template to agree with the supplied EventTemplate after [generic placeholder and whitespace normalization](../logmask_drain/metrics.py). The second and third columns change the weight of rows within each system. The last column measures whether the entire predicted group equals the labeled EventId group.

| Engine | By row | Equal weight per distinct message | Equal weight per event type | Exact grouping |
|---|---:|---:|---:|---:|
| SimpleDrain | 22.73% | 20.34% | 22.08% | 49.74% |
| Drain3 adapter | 34.40% | 33.61% | 29.94% | 72.37% |
| Anchored | 35.26% | 34.53% | 30.79% | 85.19% |
| Structured | **63.93%** | **60.46%** | **50.70%** | 85.19% |

The gain survives both checks for overrepresented events. With equal weight per event type, every system improved. In Linux, though, 85.26% by row becomes just 27.62% by event type. Rare events still matter when the goal is incident detection.

[Aggregate results](https://github.com/Taz33m/Logmask-Drain/blob/92c4749bc10439e6e3f247465cc514143fd7e1fc/benchmarks/unseen-results.json) · [Comparison code](../benchmarks/extraction.py) · [Archive checksums](../benchmarks/unseen-sha256.json)

| System | Rows | Anchored | Structured | Newly correct | Regressed | Misses in exact groups |
|---|---:|---:|---:|---:|---:|---:|
| Spark | 10,000 | 4.49% | 5.62% | 113 | 0 | 455 |
| Mac | 10,000 | 2.85% | 18.32% | 1,562 | 15 | 6,862 |
| Thunderbird | 10,000 | 18.39% | 33.16% | 1,503 | 26 | 5,208 |
| HDFS | 10,000 | 28.62% | 46.92% | 1,830 | 0 | 5,304 |
| BGL | 10,000 | 38.50% | 48.98% | 1,048 | 0 | 5,102 |
| HealthApp | 10,000 | 32.09% | 64.26% | 3,217 | 0 | 458 |
| Hadoop | 10,000 | 52.27% | 71.10% | 1,888 | 5 | 2,061 |
| OpenStack | 10,000 | 9.51% | 72.63% | 6,312 | 0 | 1,232 |
| Linux | 8,154 | 0.86% | 85.26% | 6,882 | 0 | 71 |
| Zookeeper | 10,000 | 92.15% | 85.60% | 629 | 1,284 | 1,365 |
| OpenSSH | 10,000 | 84.88% | 99.53% | 1,475 | 10 | 47 |
| Apache | 10,000 | 93.75% | 99.72% | 597 | 0 | 28 |
| HPC | 10,000 | 0.00% | 100.00% | 10,000 | 0 | 0 |

## Where it breaks next

Of 46,618 remaining template errors, 28,193 are in groups with **exactly the right members**. Improving clustering alone leaves those messages unresolved.

- **Spark** has the worst row score. One cluster contains 8,906 messages about blocks stored as bytes and 63 about blocks stored as values. Both the storage mode and size boundaries are wrong. Preserving that distinction needs a grouping change as well as better treatment of multi-token quantities.
- **Mac** has 6,862 misses in exact groups. One family loses a time unit inside a duration mask. This pass only sees masked input. A better unit boundary needs to be chosen before extraction.
- **HDFS and BGL** expose opposite boundary errors. In 3,031 HDFS rows the destination retains the slash and port around a masked address where the label calls for one variable. In 4,931 BGL rows the parser drops the literal prefix in `core.<*>`.
- **ZooKeeper** lost 1,284 matches on a single session-expiration pattern. The extractor kept the comma after the session value. The label absorbs it into the wildcard. We kept the general delimiter rule and recorded the regression.

## How to use the result

`--engine structured` first runs anchored clustering. Within a batch it uses the masked tokens of each group to recover shared delimiters, field names and some quantity boundaries. If the candidate template is already taken or two groups propose the same name, the affected proposals fall back to their original templates.

Some rules infer variables even from constants, including long integers and fields inside a changing sequence of assignments. Use `--preserve-field status` for required [plain fields](STATUS.md). Template hashes changed on 59,316 rows. Reparse both batches with the same engine and mask bundle before comparing drift. Template names can still vary across batches.

The default remains SimpleDrain. The JSONL `variables` array describes spans found by the masker. An extra wildcard in a template creates no new span. This test says nothing about redaction quality.

## Earlier benchmarks rerun

These sets informed development. The 2k orders reuse the same messages and mask bundles. Results here use conservative masks. Group membership stayed unchanged across **all** tested orders and mask profiles relative to anchored with the same inputs.

| Sample | Anchored | Structured |
|---|---:|---:|
| [32,000 rows](https://github.com/Taz33m/Logmask-Drain/blob/92c4749bc10439e6e3f247465cc514143fd7e1fc/benchmarks/loghub-results.json) in file order | 27.99% | 38.94% |
| Reversed | 28.00% | 38.95% |
| Shuffled with seed 42 | 27.99% | 38.94% |
| [99,221 rows](https://github.com/Taz33m/Logmask-Drain/blob/92c4749bc10439e6e3f247465cc514143fd7e1fc/benchmarks/extended-results.json) across ten systems | 33.29% | 78.22% |

## Reproduce the additional test

First [run both earlier benchmarks](LOGHUB_RESULTS.md#reproduce) from the repository root. Keep their inputs. Download the four additional archives, about 900 MB combined.

```sh
mkdir -p ../loghub-extra
for name in BGL HDFS Spark Thunderbird
do
  curl -fL --retry 2 "https://zenodo.org/api/records/8275861/files/$name.zip/content" -o "../loghub-extra/$name.zip"
done
python -m benchmarks.unseen ../loghub-2k ../loghub-extended ../loghub-extra --out ../unseen.json
diff benchmarks/unseen-results.json ../unseen.json
```

The runner verifies hashes and takes the first 10,000 eligible rows in file order per archive. Linux had 8,154 and Proxifier had none. Repeats within a batch stay in the sample. The four additional archives also appeared in the 2k collection. These are new texts from familiar systems. No conclusions about completely new services or streaming performance follow from this test.

All four engines receive the same conservative masks validated on the first 100 unlabeled eligible messages per batch, with a 0.4 similarity threshold. Only Content reaches the parser. The benchmark uses filtered subsets of LogPAI’s [LogHub 2.0](https://zenodo.org/records/8275861), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Only aggregate measurements are committed.
