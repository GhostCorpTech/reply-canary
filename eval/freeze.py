"""Fix the plan before the holdout is opened: probes, policy, panels and the rival's alert level."""

from reply_canary.detector import POLICY

from . import pool, replay
from .panels import PROTOCOL, SEEDS, plan_digest


def main():
    if (pool.ROOT / "holdout").exists():
        raise SystemExit("The holdout was already opened")
    rows = pool.read_rows(pool.ROOT / "dev" / "calls.jsonl")
    pool.write_json(
        PROTOCOL,
        {
            "plan": plan_digest(),
            "policy": POLICY,
            "seeds": SEEDS,
            "gap_cutoff": replay.fit(replay.load(rows, SEEDS["dev"])),
            "headline": {
                "scenario": "drop_system/30",
                "rule": "behavior",
                "metric": "Calls after which at least 80% of checks report a change",
            },
            "unit": "One whole panel. Masks inside a panel add no independent evidence.",
        },
    )


if __name__ == "__main__":
    main()
