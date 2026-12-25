# Command line and library

```bash
uv sync --frozen
uv run reply-canary compare A B --fixture system-drop
```

`--fixture` runs on synthetic replies, without a network or keys: `control`, `system-drop` or `outage`.

| Command | What it does | Paid calls |
|---|---|---:|
| `compare A B` | Tests two endpoints side by side | up to 60 + 60 |
| `baseline A --out ref.json` | Saves scored replies as a reference | 60 |
| `check B --baseline ref.json` | Compares an endpoint with that reference | up to 60 |

Exit codes: 0 no difference detected or reference saved, 1 changed, 2 wrong settings, 3 inconclusive, 4 technical failure, 130 interrupted. They make the command usable in your own CI or cron job. Add `--json` for a machine-readable report without reply texts.

## Live endpoints

`A` and `B` are names of your choice. `A` reads `RC_A_*` from the environment, `B` reads `RC_B_*`. Never put a key on the command line.

| Variable | Value |
|---|---|
| `RC_A_URL` | Base address up to the version, for example `https://api.example.com/v1`. HTTPS, or HTTP on loopback |
| `RC_A_KEY`, `RC_A_MODEL` | API key and model name |
| `RC_A_INPUT_RATE`, `RC_A_OUTPUT_RATE`, `RC_A_CACHE_RATE` | Nanodollars per token: dollars per million times 1000 |
| `RC_A_INPUT_BOUND` | Largest billed input per call, hidden additions included. 8192 suits the bundled probes |
| `RC_A_OUTPUT_LIMIT` | `max_tokens`. Reasoning models need about 1024 |
| `RC_A_CONCURRENCY` | Open requests, 8 by default |
| `RC_A_TIMEOUT_S`, `RC_A_ATTEMPTS` | Patience per attempt and number of attempts, 15 and 3 by default |

```bash
uv run reply-canary compare A B --dry-run
```

shows the largest possible bill without a call.

```bash
uv run reply-canary compare A B --models-only
```

asks each endpoint for its model list, which is free.

```bash
uv run reply-canary compare A B --budget-usd 0.10
```

runs the check. Nothing is sent once the cap could be exceeded.

Other options: `--profile behavior` ignores token counts, `--batches N` shortens the plan (without an alarm the result is then inconclusive), `--suite FILE` loads your own probes, `--max-age SECONDS` refuses an old reference.

## Break an endpoint on purpose

```bash
uv run reply-canary-proxy --system drop --percent 30 --truth truth.jsonl
```

This serves `http://127.0.0.1:8010/v1`, forwards to the endpoint in `RC_CONTROL_*` and removes the system prompt from 30% of requests. Point `RC_B_URL` at it and run `compare`. Other faults: `--system append|replace --prompt TEXT`, `--truncate-context`, and `--swap-model`, which uses `RC_SWAP_*`. Install the server extra first: `uv sync --frozen --extra server`.

## From Python

```python
import asyncio

import httpx

from reply_canary import compare
from reply_canary.transport import Endpoint, Profile


async def main():
    async with httpx.AsyncClient() as client:
        a = Endpoint(client, Profile.env("A"))
        b = Endpoint(client, Profile.env("B"))
        report = await compare(a, b, budget_nano=100_000_000)
    print(report["verdict"], report["stop"]["first"])


asyncio.run(main())
```

## Your own probes

A suite is one YAML file in the format of [`suite.yaml`](../src/reply_canary/suite.yaml): one template per family, each with a built-in generator. The loader rejects unknown fields, tags, aliases and placeholders. A saved reference only works with the suite it was made with.
