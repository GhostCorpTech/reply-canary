# Deploying the demo

Three containers on one host: `web`, `lab`, `detector`. Only `web` is published, on `127.0.0.1:$DEMO_PORT`. TLS and the public name belong to the nginx you already run.

## 1. Settings

```bash
cp .env.example .env
```

| Variable | Meaning |
|---|---|
| `DEMO_PORT` | Loopback port for your nginx. No default |
| `DEMO_ORIGIN` | Public address, `https://…` without a trailing slash |
| `DEMO_DAILY_RUNS` | Checks per day for the whole server. Each key has 10 of its own |
| `DEMO_DAILY_BUDGET_USD` | Hard cap per UTC day |
| `DEMO_RUN_BUDGET_USD` | Cap for one check. It must cover one batch at worst prices with all attempts, or every run is refused |
| `DEMO_DEADLINE_S` | A check without a verdict by then is `inconclusive`. Compare with the seconds in [our live checks](EVALUATION.md#live-checks-through-the-proxy) |
| `RC_CONTROL_*`, `RC_SWAP_*` | Address, key, model and prices. See [the CLI guide](CLI.md#live-endpoints) |

Prices are nanodollars per token: dollars per million tokens times 1000, rounded up. Set a spending limit at the provider as well. The local cap relies on `INPUT_BOUND`, and an endpoint can add hidden input.

With the sample prices one batch reserves about $0.04 and releases almost all of it, so `DEMO_RUN_BUDGET_USD=0.10` is a sensible start.

## 2. Start

```bash
docker compose -f docker-compose.demo.yml up --build --detach --wait
```

Without a daily run limit and both budgets the lab does not start.

## 3. nginx in front

```nginx
location / {
    proxy_pass http://127.0.0.1:PORT;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header Connection "";
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_buffering off;
    proxy_read_timeout 60s;
    client_max_body_size 8k;
}
```

- `X-Forwarded-For` must be overwritten, not appended. The container trusts it only from private addresses and counts failed logins by it.
- `proxy_buffering off` lets events through as they happen. A heartbeat goes out several times a second, so 60 seconds of silence means a dead run.
- Do not strip `Authorization`. The access key travels in it.

## 4. Access keys

```bash
docker compose -f docker-compose.demo.yml exec lab reply-canary-admin create-key
```

It prints a link that works for 30 days. Only a hash is stored. `list-keys`, `revoke-key ID`, `extend-key ID --days N` and `spending` do what they say.

## Resources

Limits in the compose file add up to 1.5 CPU and 448 MB of memory. Images take about 280 MB, the database grows by a few kilobytes per check, logs are capped at 30 MB per container.

## Backup

The database lives in the named volume `data`. Copy it with SQLite's own backup, never as a file while the lab is running:

```bash
docker compose -f docker-compose.demo.yml exec lab python -c "import sqlite3; s=sqlite3.connect('/data/demo.sqlite'); d=sqlite3.connect('/data/backup.sqlite'); s.backup(d); print(d.execute('pragma integrity_check').fetchone()[0])"
```

A restored copy forgets later spending and key revocations. Check both before opening the demo again.
