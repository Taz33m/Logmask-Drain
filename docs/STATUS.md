# Can 404s disappear into successful requests?

On the [LogHub OpenStack sample](https://github.com/logpai/loghub/tree/dd61d0952749ee7963bde24220d1be5ede023033/OpenStack), the default SimpleDrain threshold groups all 1,017 HTTP rows under one template. Each error remains in the raw file. A dashboard keyed by template hash sees only one bucket.

| Input order | Policy | Templates | 404s grouped with 2xx | Rows retaining a literal status |
|---|---|---:|---:|---:|
| File | Default | 1 | 41 of 41 | 0 |
| File | Preserve status | 4 | 0 of 41 | 1,017 |
| Reversed | Default | 1 | 41 of 41 | 0 |
| Reversed | Preserve status | 4 | 0 of 41 | 1,017 |

## Reproduce

From the repository root with the package installed, download the pinned public CSV. The [benchmark](../benchmarks/openstack.py) verifies its SHA-256 and prints [these aggregate counts](../benchmarks/status.json). No raw logs are distributed in this repository as part of this experiment.

```sh
curl -fL https://raw.githubusercontent.com/logpai/loghub/dd61d0952749ee7963bde24220d1be5ede023033/OpenStack/OpenStack_2k.log_structured.csv -o OpenStack.csv
python -m benchmarks.openstack OpenStack.csv
```

We used only the Content column, selected rows containing a three-digit `status: NNN` and excluded the other 983 lines. The selected rows contain 933 responses with 200, 21 with 202, 22 with 204 and 41 with 404. Both modes use the same conservative rules validated on the first 100 selected rows, a 0.4 similarity threshold and strict timeout handling. The benchmark reads response codes independently from the original text and counts 404 rows sharing a final template hash with any 2xx row.

This measures one operator-defined invariant. It does not score LogHub event labels, distinguish endpoints or show that other fields survive clustering. Splitting statuses costs three extra templates here. A high-cardinality field could create one template per request.

## Choose the field deliberately

SimpleDrain, anchored and structured compare candidates only when protected tokens match in spelling, value and position after masking. Use `--preserve-field status` for flat tokens such as `status=200`, `status:200` or `status: 200`. Repeat the flag to keep a second field distinct. Names are case sensitive. Values may contain ASCII letters, digits, underscore, dot, plus or hyphen. A changed layout can split a template even for the same value.

Use a homogeneous batch with exactly one occurrence per field on each line. Tokenization uses whitespace and has no awareness of quoting or nested data. Extract structured fields first for JSON, quoted free text or mixed formats. Missing, repeated, already masked or unsupported values stop the parse. A rejected parse leaves an existing output file untouched. Check the exit status before reusing any output.

Preserved values remain visible. Choose low-cardinality labels such as response codes. Keep credentials, usernames and personal data out of protected fields. Raw lines and captured values remain in local JSONL even when templates look anonymous.

## Compare two runs

Use a single saved bundle, the same engine and threshold, and the same protected fields. `logmask drift before.jsonl after.jsonl --fail-on-new` reports template hashes, affected row counts and one-based positions for the ten most frequent new templates. The check returns 0 when no template appeared, 1 for new templates and 2 for empty inputs, inconsistent parser settings or recorded timeouts. Command errors may also return nonzero. Read the JSON before diagnosing a failure.

A change in frequency alone can be important. Monitor counts separately. A drift warning does not prove a deployment caused an incident. Different input order, sampling and vocabulary can also change how SimpleDrain clusters the remaining tokens.
