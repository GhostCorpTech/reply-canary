"""Collect whole panels once, then replay every scenario from them.

A panel is one full check plan: sixty tasks. Each task gets a control answer, a second
independent control answer, and one answer per intervention. Models are queued separately, so
answers from the control model stay close in time and the swapped ones may drift by minutes.
"""

import argparse
import asyncio
import json
import random

from reply_canary.billing import Halt, money
from reply_canary.detector import POLICY
from reply_canary.lab.proxy import CASES, Scenario, transform
from reply_canary.probes import fingerprint, load_suite, schedule
from reply_canary.transport import Draft

from . import pool

SEEDS = {
    "dev": (310001, 310002),
    "holdout": (720001, 720002, 720003, 720004, 720005, 720006, 720007, 720008),
}
ARMS = ("A", "none", *CASES, "swap_sibling")
PROTOCOL = pool.ROOT / "protocol.json"


def panel(seed: int):
    """All calls of one panel, as (slot, arm, model, probe, draft)."""
    order = random.Random(seed ^ 0x5EED)
    for a, b in schedule(load_suite(), seed):
        arms = list(ARMS)
        order.shuffle(arms)
        for arm in arms:
            probe = a if arm == "A" else b
            draft, ops = Draft.original(probe), []
            if arm in CASES:
                draft, ops = transform(Scenario.named(arm, 100), draft)
                if not ops:
                    continue  # Too short to truncate: the unmodified answer stands in.
            model = {"swap_model": pool.SWAP, "swap_sibling": pool.SIBLING}.get(arm, pool.CONTROL)
            yield a.slot, arm, model, probe, draft


def jobs(phase: str):
    return [
        pool.Job(
            f"{seed}/{slot}/{arm}",
            model,
            probe,
            draft,
            {"panel": seed, "slot": slot, "arm": arm, "family": probe.family},
        )
        for seed in SEEDS[phase]
        for slot, arm, model, probe, draft in panel(seed)
    ]


def plan_digest() -> str:
    return fingerprint([load_suite().digest, POLICY, SEEDS, list(ARMS)])


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=list(SEEDS))
    parser.add_argument("--budget-usd", required=True, help="Cap for the whole campaign")
    args = parser.parse_args()
    if args.phase == "holdout":
        frozen = json.loads(PROTOCOL.read_text(encoding="utf-8"))
        if frozen["plan"] != plan_digest():
            raise SystemExit("The plan changed after it was frozen")
    manifest = {
        "purpose": args.phase,
        "suite": load_suite().digest,
        "seeds": list(SEEDS[args.phase]),
    }
    async with pool.client() as http:
        try:
            await pool.run(
                pool.ROOT,
                args.phase,
                manifest,
                jobs(args.phase),
                pool.live_endpoints(http),
                money(args.budget_usd),
            )
        except Halt as stop:
            raise SystemExit(f"Stopped: {stop}") from None


if __name__ == "__main__":
    asyncio.run(main())
