# Installed CLI

Install with `pip install .` under Python 3.12. To work on this checkout run `uv sync --frozen --extra server`. Prefix the commands with `uv run` if the environment is inactive.

```text
reply-canary compare A B --fixture control
reply-canary compare A B --fixture system-drop --json
reply-canary baseline A --fixture control --out reference.json
reply-canary check B --fixture system-drop --baseline reference.json
```

All fixtures are synthetic and local. The system-drop fixture always removes the required marker in B while preserving every scorable task. Its simulated usage exercises the biller. Treat the results as software checks. CLI codes are 0 for a complete negative decision or a saved reference, 1 for changed, 2 for invalid configuration, 3 for inconclusive, 4 for technical failure and 130 for interruption.

## Live profiles

Each alias reads a separate group of environment variables. A uses `RC_A_`, B uses `RC_B_`. An alias is a local identifier. Keep real values in the process environment. Never pass credentials or base addresses on the command line.

| Suffix | Value |
|---|---|
| URL | Base through the API version, HTTPS or loopback HTTP |
| KEY, MODEL | Bearer credential and model alias |
| INPUT_RATE, OUTPUT_RATE, CACHE_RATE | Integer nanodollars per token. Multiply a USD per million quote by 1,000. Use INPUT_RATE as CACHE_RATE for a flat tariff |
| INPUT_BOUND, OUTPUT_LIMIT | Confirmed upper bound on billed prompt tokens, requested maximum generation tokens |
| CONCURRENCY | Optional per-model limit |

Use a provider spending cap when the endpoint can insert unbounded hidden input. A local reserve can only enforce the configured bounds. A missing usage record holds the reservation and stops a run. Missing cache counts under differential pricing leave an unknown amount reserved. Unknown costs are visible in JSON. Reconcile them against billing before restarting. Each CLI invocation has its own cap. The demo has a persistent server ledger.

- `reply-canary compare A B --dry-run` computes the reserve from local settings.
- `reply-canary compare A B --models-only` checks the names using GET /models without generation.
- `reply-canary compare A B --budget-usd 0.05` permits real calls up to the configured per-run cap. It sends fixed probes to both third-party OpenAI-compatible endpoints. Each may rewrite messages or route to a different model. Use your own validated spending limit.
- `--profile behavior` disables the token signal before the first pair. It leaves the original weight at its neutral value. `--batches` bounds closed batches. A short plan without an alarm gives an inconclusive outcome.
- `baseline A --out reference.json` collects one control observation per slot. `check B --baseline reference.json --max-age 86400` makes B calls only after validation. The age unit is seconds. Protect references from edits. Their checksums detect accidental corruption. A historical check needs stationarity across time and repeated comparisons to the same file share its noise.
- `--suite FILE` selects a strict versioned YAML plan. Review the included probes before live usage. Scoring uses exact visible text. The system marker is scored separately from the answer body. Request IDs vary to reduce exact cache hits. Each batch contains one fixed token anchor.

For programmatic use, import `compare`, `baseline` and `check` from `reply_canary`. Pass endpoints constructed from `Endpoint(http_client, Profile.env("A"))` and a positive integer `budget_nano`. Own the lifetime of the asynchronous client, disable proxy inheritance and redirects. For a local example use `await compare(Fixture(), Fixture("system-drop"), budget_nano=10**9)`. Only explicitly attached in-memory observers see truncated text.
