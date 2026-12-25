"""Real checks over real HTTP. The detector talks to the fault proxy and learns nothing else."""

import argparse
import asyncio
import json
import random
import socket
import time

import uvicorn
from pydantic import SecretStr

from reply_canary.billing import Halt, money
from reply_canary.lab.gateway import create_gateway
from reply_canary.lab.proxy import CASES, Scenario
from reply_canary.probes import fingerprint
from reply_canary.runner import Run
from reply_canary.transport import Endpoint, Profile

from . import pool

NAME = "endtoend"
SEED = 940001
RATES = (30, 100)
CONTROLS = 10
RESULTS = pool.ROOT / NAME / "checks.jsonl"


def plan():
    cells = [("none", 0)] * CONTROLS + [(arm, rate) for arm in CASES for rate in RATES]
    checks = [
        {"id": i, "arm": arm, "rate": rate, "seed": int(fingerprint([SEED, i])[:15], 16)}
        for i, (arm, rate) in enumerate(cells)
    ]
    random.Random(SEED).shuffle(checks)
    return checks


async def serve(app):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error", access_log=False))
    task = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110
        await asyncio.sleep(0.05)
    return server, task, f"http://127.0.0.1:{port}/v1"


async def one(check, control, swap, http, budget, gate):
    app = create_gateway(
        Scenario.named(check["arm"], check["rate"]),
        control.profile,
        swap.profile,
        seed=check["seed"] ^ 0xFA17,
        client=http,
    )
    server, task, address = await serve(app)
    try:
        started = time.monotonic()
        tested = Endpoint(
            http,
            Profile(address, SecretStr("local"), pool.CONTROL, control.tariff),
            gate,
        )
        # The dearer tariff bounds a swapped call that the detector cannot see.
        tested.tariff = max(control.tariff, swap.tariff, key=lambda t: t.reserve)
        result = await Run(
            Endpoint(http, control.profile, gate),
            tested,
            seed=check["seed"],
            budget_nano=budget,
            deadline=1800,
        ).execute()
        return {
            **check,
            "verdict": result["verdict"],
            "reason": result["reason"],
            "calls": result["calls"]["A"] + result["calls"]["B"],
            "pairs": result["pairs"],
            "first": result["stop"]["first"],
            "history": [round(e, 4) for e in result["stop"]["history"]],
            "signals": {
                k: [v["up"], v["down"], v["observed"]] for k, v in result["signals"].items()
            },
            "errors": result["provider_errors"],
            "altered": sum(bool(e["operations"]) for e in app.state.log),
            "forwarded": len(app.state.log),
            "upper_nano_usd": result["cost"]["known_nano_usd"] + result["cost"]["held_nano_usd"],
            "seconds": round(time.monotonic() - started, 1),
            "at": int(time.time()),
        }
    finally:
        server.should_exit = True
        await task


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-usd", required=True, help="Cap for the whole campaign")
    parser.add_argument("--parallel", type=int, default=4, help="Open requests at a time")
    args = parser.parse_args()
    cap = money(args.budget_usd)
    ledger_path = pool.ROOT / "ledger.json"
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.touch()
    async with pool.client() as http:
        endpoints = pool.live_endpoints(http)
        gate = asyncio.Semaphore(args.parallel)
        for check in plan():
            rows = pool.read_rows(RESULTS)
            if check["id"] in {r["id"] for r in rows}:
                continue
            ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
            left = cap - sum(e["upper_nano_usd"] for e in ledger.values())
            if left <= 0:
                raise SystemExit("Stopped: budget")
            try:
                row = await one(
                    check, endpoints[pool.CONTROL], endpoints[pool.SWAP], http, left, gate
                )
            except Halt as stop:
                raise SystemExit(f"Stopped: {stop}") from None
            with RESULTS.open("a", encoding="utf-8") as out:
                out.write(json.dumps(row, sort_keys=True) + "\n")
            rows.append(row)
            ledger[NAME] = {
                "calls": sum(r["calls"] for r in rows),
                "errors": sum(sum(e.values()) for r in rows for e in r["errors"].values()),
                "upper_nano_usd": sum(r["upper_nano_usd"] for r in rows),
            }
            pool.write_json(ledger_path, ledger)
            print(row["arm"], row["rate"], row["verdict"], row["calls"], row["seconds"], flush=True)


if __name__ == "__main__":
    asyncio.run(main())
