<div align="center">

<img src="assets/logo.png" alt="Logmask-Drain logo" width="230">

# Logmask-Drain

**Group noisy logs without losing the response code.**

[Try the comparison](https://taz33m.github.io/Logmask-Drain/) · [Reproduce the OpenStack result](docs/STATUS.md) · [Video walkthrough](https://youtu.be/2YwAi0M_Jps) · [Agent workflow](skills/log-template-drift/SKILL.md)

</div>

Yesterday the orders service returned 200 and 404. Today it returns 200 and 500. The dashboard still shows two templates. **Which one changed?**

[![Compare two batches of synthetic requests and inspect the first changed response](assets/comparison.png)](https://taz33m.github.io/Logmask-Drain/)

On [1,017 OpenStack requests](docs/STATUS.md), default SimpleDrain grouped every 404 with successful responses. Adding `--preserve-field status` separated all 41 while keeping four templates. This benchmark measures whether response codes stay distinct.

## How many logs does the parser need?

In one OpenSSH sample, the old and new structured parsers both matched 99.97% of templates. Restarting the parser every 100 messages changed the result. The old parser often saw only one username and treated it as part of the event.

| Test | Structured v4 | Structured v5 |
| --- | ---: | ---: |
| OpenSSH, 100-row batches | 23.04% | **99.07%** |
| Thunderbird, 100-row batches | 33.655% | **76.19%** |
| HealthApp, 100-row batches | 53.625% | **97.675%** |

Each row measures 20,000 sampled messages. The new parser recognizes accounts by their role in an authentication event and numeric series by their structure. Across eight systems in full batches, mean template accuracy reached 89.95%. Giving each event type equal weight lowered it to 57.28%.

[Try the six-line example, inspect the separate confirmation sample and see where grouping still fails](docs/FIELDS.md).

## When different events collapse together

In a [99,221-row test across ten LogHub 2.0 systems](docs/SPARK.md#earlier-benchmarks), the optional anchored parser grouped **89,756 rows** exactly. The default grouped **46,622** with the same masks. Exact grouping checks which messages belong together. The next question is what the group should be called.

For example, `collect cpu=31,mem=50` and `collect cpu=83,mem=61` group together either way.

| Engine | Extracted template |
| --- | --- |
| `anchored` | `collect <*>` |
| `structured` | `collect cpu=<*>,mem=<*>` |

### Two operations that used to look identical

A Spark job can store a block as bytes or as values. The old parser replaced that distinction with a wildcard. The structured engine now produces two templates.

```text
Block <*> stored as bytes in memory (estimated size <*>, free <*>)
Block <*> stored as values in memory (estimated size <*>, free <*>)
```

On a fresh sample of 10,000 Spark messages, normalized template accuracy rose from **84.13% to 96.59%**. Giving each event type equal weight brings that result down to **50.98%**. [See the rarer failures and the 12-system comparison](docs/SPARK.md).

To try either engine, add `--engine structured` or `--engine anchored` to **both** parse commands below. Keep the status flag when response codes must stay distinct. Reparse both sides after switching engines or upgrading. Template hashes can change.

### Which service started?

The previous parser grouped 25 starts of one service with 4,205 starts of another. With `--engine structured`, a new service now shows up as a separate event even when the rest of the message looks identical.

```text
START: proxy pid=<VAR:PID> from=<VAR:IP>
START: indexer pid=<VAR:PID> from=<VAR:IP>
```

On 20,000 fresh Thunderbird messages, exact grouping rose from **74.36% to 95.51%**. The renderer also keeps shared punctuation and units such as `ms`. [Run the example and compare Mac, Thunderbird and OpenStack](docs/LITERALS.md).

### Where does a variable end?

For a batch with changing file numbers and addresses, choose the boundaries that match your task.

| Input | Structured with conservative masks | Anchored with component masks |
| --- | --- | --- |
| `writing shard.42` | `writing shard.<*>` | `writing shard.<VAR:NUMBER>` |
| `peer /192.0.2.3:8080` | `peer <*>` | `peer /<VAR:IP>:<VAR:PORT>` |

Use the first option to count events. Use the second when you need the port or file number in the JSONL `variables` array. [Try both and compare results on 182,554 additional logs](docs/BOUNDARIES.md).

## Compare your logs locally

Python 3.11 or newer. The default rules run on CPU without a network connection, model or API key. Use two plain-text batches with a status field on every line.

```sh
python -m pip install "git+https://github.com/Taz33m/Logmask-Drain.git"
logmask synthesize before.log --backend rules --out masks.json
logmask parse before.log --masks masks.json --preserve-field status --strict-runtime --out before.jsonl
logmask parse after.log --masks masks.json --preserve-field status --strict-runtime --out after.jsonl
logmask drift before.jsonl after.jsonl --fail-on-new
```

The comparison reports new and removed template counts and the first affected row for each top new template. Exit 1 flags a new template. Exit 2 can indicate incompatible inputs. A spike in familiar errors alone will pass. [Field syntax, exit codes and limits](docs/STATUS.md).

**Keep parsed files private.** JSONL includes original lines and extracted values. Masking helps group events. The files still contain sensitive data.

## 10-Second Example

Raw logs:

```text
INFO user=alice request_id=abc123 ip=10.0.4.9 path=/api/v1/users status=200
INFO user=bob   request_id=xyz789 ip=10.0.4.12 path=/api/v1/users status=200
```

Mask-first parsing:

```text
INFO user=<VAR:USERNAME> request_id=<VAR:REQUEST_ID> ip=<VAR:IP> path=<VAR:PATH> status=200
```

Deterministic JSONL output:

```json
{
  "template_hash": "sha1:...",
  "template": "INFO user=<VAR:USERNAME> request_id=<VAR:REQUEST_ID> ip=<VAR:IP> path=<VAR:PATH> status=200"
}
```

Default workflow: **no GPU, no model download, no API key, and no network
access at runtime.**

## Development install

From a local checkout:

```bash
python -m pip install -e ".[dev]"
```

Optional extras:

```bash
python -m pip install ".[api-llm]"   # OpenAI API candidate-mask synthesis
python -m pip install ".[drain3]"    # optional Drain3 parser adapter
python -m pip install ".[yaml]"      # YAML mask-bundle loading
```

## Quickstart

```bash
logmask synthesize sample.txt \
  --backend rules \
  --rule-mode conservative \
  --out masks.json

logmask validate-masks masks.json \
  --logs sample.txt \
  --strict

logmask parse logs.txt \
  --masks masks.json \
  --template-id-mode hash \
  --out parsed.jsonl

logmask report parsed.jsonl
```

Run `logmask --help` for the full CLI.

## Why It Exists

Raw log parsers often split one event into many templates because values look
like structure. Per-line LLM parsing can recover intent, but it is expensive,
non-deterministic, and awkward for private operational logs.

Logmask-Drain takes the middle path:

- synthesize or load reusable masks offline,
- validate every regex locally,
- preserve static context such as `request_id=`,
- replace only values with typed placeholders,
- parse future logs locally from a saved bundle.

## DeepParse Connection

Logmask-Drain is an architecture-first implementation of the core idea behind
**DeepParse: Hybrid Log Parsing with LLM-Synthesized Regex Masks**
([arXiv:2604.20553](https://arxiv.org/abs/2604.20553)):

```text
raw logs -> sample representative lines -> synthesize/load candidate masks
         -> validate locally -> save masks.json
         -> mask-first parsing -> deterministic JSONL templates
```

The LLM path never produces trusted runtime configuration directly. It produces
candidate masks. The local validator decides what survives.

## What It Is Not

Logmask-Drain is not the DeepParse authors' official artifact. It does not:

- ship the paper authors' fine-tuned DeepSeek-R1 checkpoint,
- reproduce the full paper-scale benchmark,
- include the LogBERT downstream anomaly-detection case study.

It implements the practical product boundary:

> fixed masks in, deterministic templates out.

## Mask Bundle Contract

Mask bundles are the reproducible boundary between offline synthesis and online
parsing. Runtime-relevant fields are canonically hashed as
`runtime_mask_sha256`, so parsing output can be audited and compared across
machines.

```json
{
  "name": "request_id_assignment",
  "type": "REQUEST_ID",
  "pattern": "\\brequest[_-]?id=([A-Za-z0-9_.:-]+)\\b",
  "value_group": 1,
  "replacement": "<VAR:REQUEST_ID>",
  "priority": 80,
  "enabled": true,
  "flags": ["IGNORECASE"]
}
```

With `value_group`, Logmask-Drain keeps the key and masks only the value:

```text
request_id=abc123 -> request_id=<VAR:REQUEST_ID>
```

## Safety Boundary

Strict validation rejects masks that are unsafe, broken, empty, too broad, or
semantically harmful for log parsing. This includes:

- unsupported regex flags,
- invalid `value_group` references,
- empty selected spans,
- catastrophic-looking regex structures,
- over-broad full-line captures,
- masks that hide log levels by default,
- duplicate match-equivalent masks,
- placeholder/type mismatches,
- excessive sample character coverage.

Validation examples are redacted by default. Raw examples require explicit
opt-in.

## Optional LLM Synthesis

Rules are the default and require no network. API and local LLM backends are
optional candidate generators that still pass through the same local validator.

API example:

```bash
python -m pip install ".[api-llm]"

logmask synthesize sample.txt \
  --backend api-llm \
  --provider openai \
  --model gpt-4.1-mini \
  --max-api-sample-lines 100 \
  --max-api-sample-chars 50000 \
  --candidate-report candidates.json \
  --out masks.llm.json
```

Local llama.cpp example:

```bash
logmask synthesize sample.txt \
  --backend local-llm \
  --local-provider llama-cpp \
  --llama-cli llama-cli \
  --model-path ./models/mask-synth.gguf \
  --candidate-report local-candidates.json \
  --out masks.local.json
```

Oversized API samples are rejected by default so a production log file is not
sent to a provider by accident. Use `logmask sample` first, or pass
`--allow-large-api-sample` only after reviewing the data.

## Parser Engines

`simple_drain` is the default parser engine. It is deterministic and has no
optional dependencies.

```bash
logmask parse logs.txt \
  --masks masks.json \
  --engine simple_drain \
  --template-id-mode hash \
  --out parsed.jsonl
```

For counters or delimited numeric series that appear late in a batch, sample across a representative file. The series preset leaves optional byte annotations intact. Choose `telemetry` only if those annotations should collapse into the same event.

```sh
logmask sample logs.txt --mode spread --k 100 --out sample.txt
logmask synthesize sample.txt --backend rules --rule-mode series --out series.json
logmask parse logs.txt --engine anchored --masks series.json --strict-runtime --out events.jsonl
```

For explicit state changes, `anchored` and `structured` keep the endpoints separate. Use [`--rule-mode transitions`](docs/SPARK.md#when-states-are-parameters) during synthesis if the endpoints should become parameters.

Drain3 is optional:

```bash
python -m pip install ".[drain3]"

logmask parse logs.txt \
  --masks masks.json \
  --engine drain3 \
  --template-id-mode hash \
  --out parsed.drain3.jsonl
```

Template strings and hashes may differ by engine. Parsed JSONL records parser
metadata so results remain auditable.

## Benchmarking

Toy benchmark:

```bash
logmask benchmark \
  --logs tests/fixtures/toy/logs.txt \
  --ground-truth tests/fixtures/toy/templates.csv \
  --methods drain,builtin
```

Benchmark matrix:

```bash
logmask benchmark-matrix \
  --logs logs.txt \
  --ground-truth templates.csv \
  --methods simple_raw,builtin_simple,bundle_simple \
  --masks masks.json \
  --out matrix-results.json
```

LogHub-style structured CSV benchmark:

```bash
logmask benchmark-loghub-matrix \
  --structured HDFS_2k.log_structured.csv \
  --methods simple_raw,builtin_simple,builtin_anchored,builtin_structured,drain3_raw,builtin_drain3 \
  --label-source "LogHub-2k structured CSV EventTemplate/EventId" \
  --out loghub-matrix.json
```

Logmask-Drain does not bundle LogHub data and does not make paper-scale
accuracy claims. The benchmark layer exists to make parser/template behavior
inspectable and reproducible.

Reported metrics include `GA_exact`, `PA_generic`, nullable `PA_typed`,
template count, singleton rate, runtime, mask coverage, and accepted/rejected
mask counts.

## Documentation

| Document | Description |
| --- | --- |
| [Product Requirements](docs/PRD.md) | Scope, non-goals, and release philosophy. |
| [Benchmark Matrix](docs/BENCHMARK_MATRIX.md) | Reproducibility benchmark schema and method IDs. |
| [LogHub Benchmarks](docs/LOGHUB_BENCHMARKS.md) | LogHub-style CSV contract and credibility notes. |
| [Local LLM](docs/LOCAL_LLM.md) | llama.cpp synthesis workflow. |
| [Mask Tuning](docs/MASK_TUNING.md) | Operational mask tuning guidance. |
| [Engineering Review](docs/REVIEW.md) | Current review notes and risks. |
| [Roadmap](docs/ROADMAP.md) | Planned milestones. |
| [PyPI Checklist](docs/PYPI_RELEASE_CHECKLIST.md) | Release checklist. |
| [Security Policy](SECURITY.md) | Supported versions, sensitive artifacts, and reporting guidance. |

## Development

```bash
python -m pip install -e ".[dev]" build twine
python -m pytest -q
python -m build
python -m twine check dist/*
```

Live provider tests are opt-in:

```bash
LOGMASK_RUN_LIVE_LLM_TESTS=1 python -m pytest tests/test_live_api_llm.py -q
LOGMASK_RUN_LIVE_LOCAL_LLM_TESTS=1 python -m pytest tests/test_live_local_llm.py -q
```

## License

MIT. See [LICENSE](LICENSE).

## Citation And Attribution

Logmask-Drain is inspired by the DeepParse paper's offline synthesis /
deterministic execution split:

```bibtex
@misc{deepparse2026,
  title         = {DeepParse: Hybrid Log Parsing with LLM-Synthesized Regex Masks},
  year          = {2026},
  eprint        = {2604.20553},
  archivePrefix = {arXiv}
}
```

Please cite the paper for the research idea and this repository for this
implementation.
