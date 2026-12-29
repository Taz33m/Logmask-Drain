# What happens when the batch gets smaller?

One OpenSSH sample matched **99.97%** of reference templates in both versions. Restart the parser every 100 rows and v4 falls to **23.04%**. The new structured parser keeps **99.07%**. In a short window, an account name often stays constant. A parser that relies on seeing a second name can mistake the first one for part of the event.

## Try it

With Logmask installed from this checkout, run the following in an empty directory.

```sh
cat > events.log <<'LOG'
readings=12|19|24
readings=13|22|26|28
WATTS : 13 24 56
WATTS : 14 25 57
Failed password for service from ::ffff:192.0.2.7 port 2048 ssh2
Accepted publickey for service from ::ffff:192.0.2.7 port 2048 ssh2
LOG
logmask synthesize events.log --backend rules --out masks.json
logmask parse events.log --engine structured --masks masks.json --strict-runtime --out parsed.jsonl
python -c 'import json; print(*dict.fromkeys(json.loads(row)["template"] for row in open("parsed.jsonl")), sep="\n")'
```

```text
readings=<*>
WATTS : <*>
Failed password for <*> from <*> port <*> ssh2
Accepted publickey for <*> from <*> port <*> ssh2
```

Anchored and structured v5 recognize a single named sequence of at least three numbers separated consistently by commas, pipes or double hashes. They also recognize trailing numeric records with named fields and comma-separated components. An uppercase channel followed by a separate colon and at least three numbers becomes a single payload when two or more positions vary across the batch. If position or width carries meaning in your application, check these templates before using them for alerts.

For supported authentication methods, the account slot is identified by the surrounding outcome, method, peer and port. The outcome, authentication method and explicit invalid-user distinction stay separate. Structured also treats a mapped IP address as one field.

**Template generalization does not redact the input.** The parser changes its grouping and template text. Original lines, masked text and extracted spans retain their existing semantics. Use the series mask profile when you want a typed span for a supported sequence. SimpleDrain remains the default. Reparse both batches before comparing template hashes across versions.

## New messages across eight systems

We froze the [field rules](https://github.com/Taz33m/Logmask-Drain/commit/1c5653338ba21b884c4845ebda3166dc7041fe2a) before inspecting the primary comparison. We filtered out every message text from six earlier samples across all systems. We then sampled 145,620 of 25,894,862 eligible rows. Each system supplied 20,000 rows except Hadoop, which had 5,620 left. Systems had appeared before. Repeats within a sample remain.

| Metric, equal weight per system | v4 | v5 |
| --- | ---: | ---: |
| Exact template match | 84.44% | **89.95%** |
| Equal weight per distinct message within each system | 84.44% | 90.00% |
| Equal weight per event type within each system | 56.39% | 57.28% |
| Exact grouping | 91.35% | **96.31%** |

A template must match in full after normalizing placeholder types and whitespace. For exact grouping, every member of the predicted group must match the labeled group. Each run verifies the complete partition between anchored and structured. Comparisons use the same conservative masks validated on the first 100 messages, with labels withheld from parsing.

**HealthApp contributed all 8,810 extra matches.** Its score rose from 10,915 to 19,725 of 20,000. The gains comprised 4,360 delimited sequences, 3,577 numeric reports and 873 nested records. Predicted groups fell from 4,494 to 110 against 42 reference groups. Exact grouping rose from 59.95% to 99.635%. Removing the two most frequent labels still leaves 10,830 correct templates out of 11,105, up from 6,380. Reversing and shuffling the three systems below preserved their full-batch match counts.

[Baseline](../benchmarks/fields-before.json) · [Results](../benchmarks/fields-results.json) · [Ordering and batch sizes before](../benchmarks/fields-checks-before.json) · [After](../benchmarks/fields-checks.json)

## Batch size and independent confirmation

We restarted masking and clustering for each successive window in sampled file order. These are the same sampled rows seen at different batch sizes, not additional observations or contiguous production traces.

| System | 100 rows, v4 → v5 | 500 rows | 1,000 rows | 20,000 rows |
| --- | ---: | ---: | ---: | ---: |
| HealthApp | 53.625 → 97.675% | 54.26 → 98.31% | 54.415 → 98.465% | 54.575 → 98.625% |
| OpenSSH | 23.04 → 99.07% | 49.775 → 99.56% | 65.95 → 99.68% | 99.97 → 99.97% |
| Thunderbird | 33.655 → 76.19% | 33.975 → 76.51% | 34.05 → 76.585% | 76.935 → 76.935% |

The 100-row diagnostic exposed 8,492 Thunderbird misses where the address mask retained a fixed `::ffff:` prefix. We added a [mapped-address rule](https://github.com/Taz33m/Logmask-Drain/commit/cd1f3e5e41ffde27c7ae31b56b95df1769d7feb1) and reran all comparisons. The table includes that follow-up. It left the primary full-batch results unchanged.

We checked the change on **20,000 more messages** excluded from every prior sample. The intermediate column isolates the effect of handling the mapped address.

| Independent check | v4 | Field rules alone | Final v5 |
| --- | ---: | ---: | ---: |
| OpenSSH, 100 rows per batch | 24.86% | 99.12% | **99.12%** |
| Thunderbird, 100 rows per batch | 34.51% | 34.68% | **77.58%** |
| OpenSSH, all 10,000 together | 79.50% | 99.94% | 99.94% |
| Thunderbird, all 10,000 together | 77.62% | 77.62% | 77.62% |

[Baseline](../benchmarks/fields-confirm-before.json) · [Field rules alone](../benchmarks/fields-confirm-intermediate.json) · [Final](../benchmarks/fields-confirm.json)

## Limits that matter in use

- **OpenSSH grouping can still fail.** The independent 10,000-row batch had 9,994 correct templates but only 3,204 exactly grouped rows in v5. Both versions split one reference group into 6,794 ordinary failures and two lines containing `invalid user` with no account before `from`. The reference groups these together. We kept the explicit distinction visible. In 100-row windows exact grouping reached 98.68%.
- **Rare types remain hard.** HealthApp scored 42.86% when each event type counted equally. Thunderbird scored 27.03% and accounted for 4,613 of 11,336 primary misses. Of those 4,613, 3,966 already belonged to the right group. Parenthesized hostnames, source locations and static arguments still cause errors.
- **Labels can favor a different representation.** The older HealthApp 2k reference expects separate numeric slots for some reports. Its v5 match rate is 53.35%. In the new Spark sample, 717 messages retained quotes that the label drops.

## Regression runs

Mean template accuracy uses conservative masks and file order. The historical samples informed development. Their gains should be interpreted as regression checks. SimpleDrain and Drain3 scores were unchanged.

| Rows | Mean v4 → v5 | Additional matches |
| --- | ---: | ---: |
| [32,000](../benchmarks/loghub-results.json) | 45.38 → 46.56% | 380 |
| [99,221](../benchmarks/extended-results.json) | 82.40 → 86.02% | 3,625 |
| [128,154](../benchmarks/unseen-results.json) | 81.59 → 84.28% | 3,500 |
| [113,884](../benchmarks/transfer-results.json) | 81.96 → 85.76% | 4,561 |
| [182,554](../benchmarks/boundaries-results.json) | 80.02 → 85.55% | 12,171 |
| [160,000](../benchmarks/literals-results.json) | 82.49 → 90.35% | 12,585 |

## Reproduce

Use Python 3.12 with Drain3 0.9.11. Follow the [dataset setup](LOGHUB_RESULTS.md#reproduce) and [additional archive instructions](EXTRACTION.md#reproduce-the-additional-test). Run from the repository root with Git history available.

```sh
set -- ../loghub-2k ../loghub-extended ../loghub-extra
python -m benchmarks.transfer "$@" --fields --out ../current.json
diff benchmarks/fields-results.json ../current.json
python -m benchmarks.challenges "$@" --fields --out ../checks.json
diff benchmarks/fields-checks.json ../checks.json
python -m benchmarks.challenges "$@" --confirm --out ../confirm.json
diff benchmarks/fields-confirm.json ../confirm.json

baseline=$(mktemp -d)
git archive 6b933eeb4cae9ac08b3f80080442441464b39dec logmask_drain | tar -x -C "$baseline"
PYTHONPATH="$baseline:$PWD" python benchmarks/transfer.py "$@" --fields --out ../previous.json
diff benchmarks/fields-before.json ../previous.json
PYTHONPATH="$baseline:$PWD" python benchmarks/challenges.py "$@" --fields --out ../prior-checks.json
diff benchmarks/fields-checks-before.json ../prior-checks.json
PYTHONPATH="$baseline:$PWD" python benchmarks/challenges.py "$@" --confirm --out ../prior-confirm.json
diff benchmarks/fields-confirm-before.json ../prior-confirm.json
```

To isolate the address change, repeat the last comparison with a fresh temporary directory and commit `1c56533` against `fields-confirm-intermediate.json`. The [sampler](../benchmarks/transfer.py) checks archive hashes, rebuilds earlier samples, then uses seeds 31013 and 92843. Compare eligible counts and position digests between versions. Only aggregates from filtered subsets of [LogPAI LogHub 2.0](https://zenodo.org/records/8275861), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), are included.
