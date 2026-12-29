# Where does a variable end?

In `shard.42`, the word and dot tell a reader what the number identifies. In `/192.0.2.3:8080`, a reader counting connections may want the whole address in one slot. A reader comparing destination ports needs the port separately.

## Try both

Run these commands with Logmask installed from this checkout. The inputs are synthetic.

```sh
cat > copies.log <<'LOG'
copy shard.42 to /192.0.2.3:8080
copy shard.53 to /192.0.2.4:8080
LOG
logmask synthesize copies.log --backend rules --out whole.json
logmask parse copies.log --masks whole.json --engine structured --strict-runtime --out whole.jsonl
logmask synthesize copies.log --backend rules --rule-mode components --out parts.json
logmask parse copies.log --masks parts.json --engine anchored --strict-runtime --out parts.jsonl
python - <<'PY'
import json
for name in ("whole", "parts"):
    with open(name + ".jsonl") as stream:
        first = json.loads(next(stream))
    print(first["template"])
    print([v["type"] for v in first["variables"]])
PY
```

| Output | Template | Recorded variable types |
|---|---|---|
| Whole | `copy shard.<*> to <*>` | IP |
| Parts | `copy shard.<VAR:NUMBER> to /<VAR:IP>:<VAR:PORT>` | NUMBER, IP, PORT |

**Structured v3** recognizes decimal suffixes when a group agrees on the prefix and punctuation. A fixed name like `app.1` stays literal. A run of three or more dots can mark a counter even when the value stays zero. It recognizes slashed addresses, optional ports and adjacent action labels. It leaves incompatible or colliding name proposals alone. Only masked input enters the renderer. The grouping algorithm and SimpleDrain default are unchanged.

**Component masks** select original character spans before clustering. They handle numbered names, signed block numbers, numbered file paths, bracketed source locations and IPv4 ports. Use anchored to keep their delimiters intact. A wildcard added during rendering creates no new span. A port recorded as a variable does not force separate groups per port. Check the accepted masks on a representative sample, then reuse the bundle. JSONL retains raw lines and values. Reparse both sides of a drift comparison when upgrading or changing masks.

## Fresh test

We [froze the parser](https://github.com/Taz33m/Logmask-Drain/commit/ce5295640346cf4670aab8711ee8a3dcc520bd59) before inspecting the new scores. From 28,475,385 eligible rows, we evaluated **182,554 messages across 11 systems**. All four earlier samples were excluded by exact Content across all systems. The systems themselves are familiar. This tests transfer to new text, with repeats allowed in each batch.

| System | Rows | Template match v2 | Template match v3 | v3 with event types weighted equally |
|---|---:|---:|---:|---:|
| BGL | 20,000 | 30.905% | 94.99% | 51.45% |
| HDFS | 20,000 | 62.17% | 99.99% | 93.79% |
| Hadoop | 20,000 | 71.785% | 71.83% | 53.72% |
| All 11 systems, equal weight | 182,554 | 64.68% | 73.95% | 58.13% |

The other eight systems had unchanged scores. Of 20,390 additional matches, **20,381 came from BGL and HDFS**. Reversing and shuffling each target batch preserved both scores. Exact grouping averaged 83.32% in both versions. The runner checks the full partition of rows against anchored in each run. No labels participate in parsing.

- **BGL** recovered 12,781 cases of `generating core.<*>`. Removing the two largest event types from scoring leaves 4,256 matches among 5,258 rows. Weighting all 132 types equally reveals weaker coverage on the long tail. Of 1,002 remaining misses, 272 keep an extra comma and 255 retain a fixed mount point.
- **HDFS** missed two templates. A long negative block ID was partly masked as hexadecimal. Another message named two replication targets where the label uses a single slot. That second case split an 18-row group into 17 and 1, so exact grouping was 99.91%.
- Across all systems, giving each distinct message equal weight within its system yielded 62.76% → 71.96%. Giving each event type equal weight yielded 53.25% → 58.13%. The metric compares complete EventTemplate text after [placeholder and whitespace normalization](../logmask_drain/metrics.py). It does not measure redaction or typed span accuracy.

[Previous parser](https://github.com/Taz33m/Logmask-Drain/blob/0ad4c46a147c5314f50e4c3af4445de331d73a26/benchmarks/boundaries-before.json) · [New parser](https://github.com/Taz33m/Logmask-Drain/blob/0ad4c46a147c5314f50e4c3af4445de331d73a26/benchmarks/boundaries-results.json) · [Ordering, masks and engines](https://github.com/Taz33m/Logmask-Drain/blob/0ad4c46a147c5314f50e4c3af4445de331d73a26/benchmarks/boundaries-checks.json)

## Why both modes exist

The older HDFS labels retain `blk_`, the slash and separate host and port slots. LogHub 2.0 assigns a single placeholder to each complete ID and address. We crossed both engines with both mask profiles, validating on the same 100 evenly spaced messages per batch.

| Template match | Conservative + anchored | Conservative + structured | Components + anchored | Components + structured |
|---|---:|---:|---:|---:|
| HDFS 2k | 0% | 0% | **99.75%** | 77.25% |
| HDFS fresh | 34.50% | **99.99%** | 0% | 0% |
| BGL fresh | 20.13% | **92.85%** | 84.23% | 90.31% |
| ZooKeeper 2k | 50.00% | 64.55% | 81.70% | **96.25%** |

Use the output shape your workflow needs. Exact text scoring penalizes every extra delimiter or placeholder. These columns are separate configurations. The main comparison above keeps the original conservative masks validated on the **first** 100 messages. Switching to evenly spaced validation changes which masks are accepted and costs BGL 429 matches in this sample.

## Regression checks

| Earlier batch | Mean template match v2 → v3 | BGL v3 | HDFS v3 |
|---|---:|---:|---:|
| [32,000 rows](https://github.com/Taz33m/Logmask-Drain/blob/0ad4c46a147c5314f50e4c3af4445de331d73a26/benchmarks/loghub-results.json) | 40.03% → 42.42% | 80.65% | 0% |
| [99,221 rows](https://github.com/Taz33m/Logmask-Drain/blob/0ad4c46a147c5314f50e4c3af4445de331d73a26/benchmarks/extended-results.json) | 79.13% → 79.15% | — | — |
| [128,154 rows](https://github.com/Taz33m/Logmask-Drain/blob/0ad4c46a147c5314f50e4c3af4445de331d73a26/benchmarks/unseen-results.json) | 71.52% → 79.39% | 98.29% | 99.80% |
| [113,884 rows](https://github.com/Taz33m/Logmask-Drain/blob/0ad4c46a147c5314f50e4c3af4445de331d73a26/benchmarks/transfer-results.json) | 69.62% → 77.48% | 92.84% | 100% |

The table uses conservative masks, structured rendering and file order. No system's aggregate template score fell in those comparisons. Individual rows can regress. In the 128,154-row batch, retaining the prefix of a numbered log file cost ZooKeeper two matches while address handling gained six. The [Spark and Hadoop checks](https://github.com/Taz33m/Logmask-Drain/blob/0ad4c46a147c5314f50e4c3af4445de331d73a26/benchmarks/challenges-results.json) and [OpenStack status check](https://github.com/Taz33m/Logmask-Drain/blob/0ad4c46a147c5314f50e4c3af4445de331d73a26/benchmarks/status.json) were rerun too.

## What breaks next

- **Thunderbird** merged 3,764 starts of one service with 24 of another. Both share a process ID field and an address. The service name disappeared.
- **OpenSSH** scored 36.94% exact grouping. One extra word split a 12,613-row event into 12,612 and 1. The strict metric removes credit from the entire event. There were no mixed groups.
- **HealthApp** split one numeric series into 4,218 groups. In a follow-up with evenly spaced validation, the existing `series` masks raised grouping from 12,245 to 16,463 correct rows and template matches from 11,087 to 15,305 out of 20,000.
- **Mac** scored 12.41% template match despite 90.55% grouping. Quotes and units consumed by masks account for two common failures. Across all systems, 28,924 of 48,440 remaining template misses already have exactly the right group.

## Reproduce

This page describes v3. Use commit `0ad4c46` to reproduce the historical numbers. The same commands on main compare against [the latest reruns](LITERALS.md#earlier-samples).

Use Python 3.12 with Drain3 0.9.11. Follow the [earlier dataset instructions](LOGHUB_RESULTS.md#reproduce) and [download the four additional archives](EXTRACTION.md#reproduce-the-additional-test). From the repository root, run the [previous file-wide sample](SPARK.md#reproduce) and then the commands below. The baseline command requires Git history.

```sh
python -m benchmarks.transfer ../loghub-2k ../loghub-extended ../loghub-extra --boundaries --out ../new.json
diff benchmarks/boundaries-results.json ../new.json
python -m benchmarks.challenges ../loghub-2k ../loghub-extended ../loghub-extra --boundaries --out ../checks.json
diff benchmarks/boundaries-checks.json ../checks.json

baseline=$(mktemp -d)
git archive 02380e1b320ac3ef72f8e87217c25f817dd297b5 logmask_drain benchmarks | tar -x -C "$baseline"
PYTHONPATH="$baseline:$PWD" python benchmarks/transfer.py ../loghub-2k ../loghub-extended ../loghub-extra --boundaries --out ../previous.json
diff benchmarks/boundaries-before.json ../previous.json
```

The [sampler](https://github.com/Taz33m/Logmask-Drain/blob/0ad4c46a147c5314f50e4c3af4445de331d73a26/benchmarks/transfer.py) verifies archive hashes, reconstructs the previous seed-42 sample, excludes its messages, then uses seed 9173 to sample up to 20,000 rows per archive without replacement. Linux, Proxifier and ZooKeeper had no eligible rows left. We restored file order and checked position digests across versions. Timed batches move cyclic collection outside regex calls and still fail on any runtime timeout. Only aggregates from filtered subsets of LogPAI’s [LogHub 2.0](https://zenodo.org/records/8275861), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), are included.
