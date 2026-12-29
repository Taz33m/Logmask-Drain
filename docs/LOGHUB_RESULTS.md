# When one wildcard eats a whole event

> **Historical results for anchored v2 and structured v1.** See the [Spark analysis](SPARK.md) and [latest rerun](BOUNDARIES.md). The commands below compare output with the JSON in your checkout. To reproduce the tables on this page, use [revision 92c4749](https://github.com/Taz33m/Logmask-Drain/tree/92c4749bc10439e6e3f247465cc514143fd7e1fc).

On Hadoop, one seven-token template made entirely of wildcards swallowed 844 of 2,000 messages. SimpleDrain gives a wildcard the same vote as an exact match. As a cluster loses words it can become easier to join, eventually absorbing unrelated messages of the same length.

`--engine anchored` requires matching literal tokens or matching typed masks. A free wildcard contributes zero. The engine also rejects conflicting leading words, pairs of changed words, field labels and distinct codes such as HTTPS and SOCKS5. Existing `--preserve-field` constraints still apply. A single changed value such as `status=500` can otherwise disappear. Keep the [status check](STATUS.md) for that requirement.

[Follow-up on template extraction](EXTRACTION.md) · The structured engine keeps anchored groups intact and recovers syntax inside wildcard tokens.

## Larger test after freezing the parser

[LogPAI's LogHub 2.0](https://zenodo.org/records/8275861) · [Aggregate results](https://github.com/Taz33m/Logmask-Drain/blob/92c4749bc10439e6e3f247465cc514143fd7e1fc/benchmarks/extended-results.json) · [Archive digests](../benchmarks/extended-sha256.json)

From each of the ten archives under 9 MB, we skipped any Content string seen anywhere in the 16 small CSVs, then took the first 10,000 eligible rows in file order. Proxifier had 9,221. We kept duplicates within each new batch. The systems overlap the original collection. This tests unseen message text within familiar systems. It cannot establish generalization to new services, long-running production streams or the complete LogHub 2.0 corpus.

In the first three columns, all engines received the same conservative masks validated on the first 100 eligible messages in each batch. **Anchored grouped 88,214 of 99,221 rows exactly**, compared with 46,622 for SimpleDrain. The table weights systems equally. The final column is a follow-up experiment using the same parser with `series` masks and 100 evenly spaced samples after inspecting failures.

| System | SimpleDrain | Drain3 | Anchored | Anchored + spread series |
|---|---:|---:|---:|---:|
| Apache | 100.00% | 100.00% | 100.00% | 100.00% |
| HPC | 0.50% | 100.00% | 100.00% | 100.00% |
| Hadoop | 25.80% | 88.11% | 90.78% | 90.78% |
| HealthApp | 28.92% | 68.57% | 68.35% | 85.19% |
| Linux | 45.96% | 94.14% | 94.49% | 94.55% |
| Mac | 54.45% | 46.87% | 80.16% | 80.16% |
| OpenSSH | 55.67% | 96.39% | 100.00% | 100.00% |
| OpenStack | 8.15% | 10.87% | 85.03% | 85.03% |
| Proxifier | 52.68% | 0.00% | 71.42% | 71.42% |
| Zookeeper | 98.19% | 99.20% | 97.47% | 97.47% |
| Mean | 47.03% | 70.41% | 88.77% | 90.46% |

**Where it still breaks**

- Proxifier gives four different labels to 7,305 close events depending on whether optional byte annotations are present. The earlier 2k labels treated them as one event. Collapsing the annotations with `telemetry` scores 100% on the small set but 20.06% on the larger one. Use `series` or conservative masks when layout matters.
- HealthApp’s first 100 records missed a later numeric series. One event fragmented into 1,684 groups. Spreading the validation sample helped, though a structured parser may still be preferable.
- On Zookeeper the anchored engine lost 0.72 percentage points to SimpleDrain. A stricter match can split legitimate variations. On OpenStack, the larger sample still has 1,497 rows in mixed clusters.
- Exact grouping does not mean correct variable boundaries. The larger test's mean normalized template match was 21.55% for SimpleDrain, 31.18% for Drain3 and 33.29% for anchored. HPC reached 100% grouping with 0% template match. Do not use these grouping scores as evidence of anonymization.

## First pass and tuning

[First-pass results before tuning on the remaining systems](https://github.com/Taz33m/Logmask-Drain/blob/d50f0e353b4c52f7601dd83210185489754ad40a/benchmarks/loghub-results.json) · [Final 2k results](https://github.com/Taz33m/Logmask-Drain/blob/92c4749bc10439e6e3f247465cc514143fd7e1fc/benchmarks/loghub-results.json)

The eight development systems were Apache, BGL, Hadoop, HDFS, Linux, OpenSSH, OpenStack and Spark. The first anchored version raised mean exact grouping on the other eight systems from 42.96% to 67.51% with conservative masks. The second pass used failures from those systems to revise code and label matching and add optional measurement masks. The `split` field records the **first** pass assignment only. All numbers below are development results.

| System | SimpleDrain | Drain3 | Anchored | Anchored + telemetry |
|---|---:|---:|---:|---:|
| Android | 37.85% | 60.20% | 71.55% | 71.55% |
| Apache | 100.00% | 100.00% | 100.00% | 100.00% |
| BGL | 34.90% | 80.20% | 97.35% | 97.35% |
| HDFS | 99.75% | 99.75% | 99.75% | 99.75% |
| HPC | 36.20% | 74.10% | 74.65% | 74.65% |
| Hadoop | 19.50% | 95.35% | 97.55% | 97.55% |
| HealthApp | 15.25% | 57.55% | 57.60% | 83.30% |
| Linux | 64.70% | 68.40% | 67.95% | 67.95% |
| Mac | 51.60% | 66.10% | 79.60% | 79.60% |
| OpenSSH | 52.60% | 71.80% | 92.50% | 92.50% |
| OpenStack | 17.95% | 29.85% | 88.10% | 88.10% |
| Proxifier | 2.55% | 0.10% | 52.65% | 100.00% |
| Spark | 92.00% | 90.75% | 92.00% | 92.00% |
| Thunderbird | 51.10% | 94.00% | 94.50% | 94.50% |
| Windows | 56.20% | 56.30% | 99.25% | 99.25% |
| Zookeeper | 92.95% | 96.65% | 99.05% | 99.05% |
| Mean | 51.57% | 71.32% | 85.25% | 89.82% |

Each 2k file contributes 2,000 messages. With telemetry masks, mean anchored grouping was 89.82% in file order, 89.73% in reverse and 89.78% in a seeded shuffle. Mask bundles stayed fixed across order changes. These are separate batch fits. Individual template identities can still change.

## Scoring and interpretation

- **GA** gives a row credit only when its entire predicted group equals its entire EventId group. A single outlier can invalidate a very large group. **FGA** is twice the number of exact groups divided by the sum of predicted and labeled group counts. This gives rare events more influence.
- **PA** measures exact EventTemplate text after the repository's generic placeholder and whitespace normalization. It does not score typed spans. We used the supplied labels without editing. Only Content goes into the parser.
- The matrix JSON includes `grouping.merged_rows` for rows in clusters containing several event IDs and `grouping.split_rows` for rows whose event spans several clusters. Subtract `both_rows` once when adding these. A mismatch can reflect an annotation choice.
- All engines use a 0.4 threshold. We score final normalized template hashes, including for the optional Drain3 adapter. Its own numeric parameterization is disabled. These results measure this integration. Published leaderboard settings may differ.
- The larger sample used the [frozen parser](https://github.com/Taz33m/Logmask-Drain/commit/0032c209e06732482353229176dd5635f5c35d83). The initial comparison and the later spread experiment use different validation samples. All are batch comparisons with validation on unlabeled input from the batch itself.

## Reproduce

Use Python 3.12 from a checkout. Run the first command in a clean environment. The small runner downloads only the [pinned LogHub CSVs](https://github.com/logpai/loghub/tree/dd61d0952749ee7963bde24220d1be5ede023033) when given `--download`. Both runners check hashes. The parser itself stays offline. Keep the datasets outside the repository.

```sh
python -m pip install -e '.[drain3]' 'drain3==0.9.11'
python -m benchmarks.loghub ../loghub-2k --download --out ../small.json
diff benchmarks/loghub-results.json ../small.json

mkdir -p ../loghub-extended
for name in Apache Hadoop HealthApp HPC Linux Mac OpenSSH OpenStack Proxifier Zookeeper
do
  curl -fL --retry 2 "https://zenodo.org/api/records/8275861/files/$name.zip/content" -o "../loghub-extended/$name.zip"
done
python -m benchmarks.extended ../loghub-2k ../loghub-extended --out ../large.json
diff benchmarks/extended-results.json ../large.json
```

The runners emit aggregate scores only. In the JSON, `masked` means conservative rules and `spread` means series rules validated on the spread sample. Other profiles use the first 100 rows. LogHub 2.0 is by LogPAI, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The larger benchmark uses filtered subsets and computes new metrics. No source logs are included. See [the matrix guide](BENCHMARK_MATRIX.md) for local datasets.
