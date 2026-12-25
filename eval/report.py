"""Rebuild every published number from committed receipts. No network, keys or clock."""

import argparse
import json
from collections import Counter

from reply_canary.billing import Usage
from reply_canary.detector import POLICY

from . import calibrate, pilot, pool, replay, simulation, stats, tables
from .endtoend import NAME as LIVE
from .endtoend import plan as live_plan
from .panels import PROTOCOL, SEEDS, plan_digest

METRICS = pool.ROOT / "metrics.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def spending() -> dict:
    """Price every receipt again. The ledger must agree with the sum of its calls."""
    ledger = read(pool.ROOT / "ledger.json")
    for name in ("calibration-1", "calibration", "dev", "holdout"):
        rows = pool.read_rows(pool.ROOT / name / "calls.jsonl")
        total = sum(pool.charge(r, (pool.TARIFFS | pool.RETIRED)[r["model"]]) for r in rows)
        if ledger[name]["calls"] != len(rows) or ledger[name]["upper_nano_usd"] != total:
            raise ValueError(f"ledger differs from receipts in {name}")
    return {
        "runs": ledger,
        "calls": sum(e["calls"] for e in ledger.values()),
        "upper_nano_usd": sum(e["upper_nano_usd"] for e in ledger.values()),
    }


def routes(rows) -> dict:
    """Same request, same alias, different token counts: one name hides several backends."""
    shapes = Counter()
    for r in rows:
        if r["probe"] == "anchor" and r["usage"]:
            detail = Usage(**r["usage"]).reasoning is not None
            shapes[f"{r['model']}|{r['usage']['prompt']}|{'detail' if detail else 'bare'}"] += 1
    return dict(sorted(shapes.items()))


def live(rows) -> dict:
    if [r["id"] for r in rows] != [c["id"] for c in live_plan()][: len(rows)]:
        raise ValueError("live checks were reordered or dropped")
    controls = [r for r in rows if r["arm"] == "none"]
    alarms = sum(r["verdict"] == "changed" for r in controls)
    usable = [r for r in rows if r["verdict"] in ("changed", "no_difference_detected")]
    return {
        "checks": len(rows),
        "controls": len(controls),
        "false_alarms": alarms,
        "false_alarm_upper": round(stats.exact_upper(alarms, len(controls)), 4),
        "cells": [
            {k: r[k] for k in ("arm", "rate", "verdict", "reason", "calls", "seconds", "first")}
            | {
                "altered": r["altered"],
                "failed": sum(sum(e.values()) for e in r["errors"].values()),
            }
            for r in sorted(rows, key=lambda r: r["id"])
        ],
        "full_plan_seconds": sorted(r["seconds"] for r in usable if r["calls"] == 120),
        "max_upper_nano_usd": max(r["upper_nano_usd"] for r in rows),
    }


def compute() -> dict:
    protocol = read(PROTOCOL)
    if protocol["plan"] != plan_digest() or protocol["policy"] != json.loads(json.dumps(POLICY)):
        raise ValueError("the frozen protocol does not match the code")
    split = {}
    for phase in ("dev", "holdout"):
        rows = pool.read_rows(pool.ROOT / phase / "calls.jsonl")
        split[phase] = rows, replay.load(rows, SEEDS[phase])
    cutoff = replay.fit(split["dev"][1])
    if cutoff != protocol["gap_cutoff"]:
        raise ValueError("the simple rule was retuned after the freeze")
    rows, panels = split["holdout"]
    return {
        "gap_cutoff": cutoff,
        "scenarios": replay.replay(panels, cutoff),
        "false_alarms": replay.false_alarms(panels, cutoff),
        "answers": replay.answers(rows),
        "routes": routes(pool.read_rows(pool.ROOT / "calibration" / "calls.jsonl")),
        "live": live(pool.read_rows(pool.ROOT / LIVE / "checks.jsonl")),
        "spending": spending(),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Fail on any difference")
    check = parser.parse_args().check
    pilot.main(check)
    simulation.main(check)
    calibration = pool.ROOT / "calibration"
    fresh = calibrate.summarize(pool.read_rows(calibration / "calls.jsonl"))
    metrics = json.loads(json.dumps(compute()))
    if check:
        if read(calibration / "summary.json") != fresh:
            raise SystemExit("Calibration summary differs from its receipts")
        if read(METRICS) != metrics:
            raise SystemExit("Metrics differ from the receipts")
    else:
        pool.write_json(calibration / "summary.json", fresh)
        pool.write_json(METRICS, metrics)
    tables.publish(metrics, read(simulation.OUTPUT), fresh, check)
    print("Every published number matches its receipts" if check else "Report rebuilt")


if __name__ == "__main__":
    main()
