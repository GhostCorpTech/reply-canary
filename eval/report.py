"""Offline release gate. Verify evidence, frozen configuration and derived output."""

import argparse
import json
from pathlib import Path

from reply_canary.billing import Tariff, Usage
from reply_canary.detector import POLICY
from reply_canary.probes import fingerprint, load_suite, unique_object

from . import pilot_report, simulation, tables
from .collect import plan
from .replay import panels, resample, trajectory

PUBLIC = Path("eval/evidence")


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_object)


def verify_panel(data):
    if data["suite"] != load_suite().digest:
        raise ValueError("suite changed")
    calls = list(plan(data["purpose"], data["seed"]))
    if len(calls) != len(data["rows"]) or len(calls) != 420:
        raise ValueError("incomplete panel")
    for idx, (r, (phase, p, arm, variant, _)) in enumerate(zip(data["rows"], calls, strict=True)):
        if [r[k] for k in ("call", "part", "slot", "family", "profile", "kind")] != [
            idx,
            phase,
            p.slot,
            p.family,
            arm,
            variant,
        ]:
            raise ValueError("invalid row assignment")
        rate = Tariff(**data["profiles"][arm]["tariff"])
        u = Usage.model_validate(r["usage"]) if r["usage"] is not None else None
        if r["cost"] != rate.bill(u):
            raise ValueError("cost cannot be reconciled")
        if (r["observation"] is None) != bool(r["error"]):
            raise ValueError("unscored success or scored error")
        if r["observation"] and (not u or r["observation"]["tokens"] != u.prompt):
            raise ValueError("token count mismatch")
    return data


def fit_gap(dev):
    """Freeze a joint-success gap on whole dev control paths. Sparse dev makes it exploratory."""
    import random

    maxima = []
    rng = random.Random(74145)
    for panel in dev:
        path = [p for p, c in trajectory(panel, "none", 0, rng)]
        if any(p is None for p in path):
            continue
        for _ in range(500):
            gaps = [p.b.success - p.a.success for p in path]
            flips = [d * (1 if rng.getrandbits(1) else -1) for d in gaps]
            maxima.append(max(abs(sum(flips[:j])) / j for j in range(12, 61, 12)))
    if not maxima:
        raise ValueError("need complete dev controls")
    return sorted(maxima)[(99 * len(maxima) + 99) // 100 - 1]


def verify_experiment(path):
    protocol = read(path)
    if protocol["policy"] != fingerprint(POLICY):
        raise ValueError("policy changed")
    seen = set()
    split = {}
    for phase in ("dev", "holdout"):
        groups = []
        for item in protocol[phase]:
            data = verify_panel(read(path.parent / (item["id"] + ".json")))
            if (
                fingerprint(data) != item["checksum"]
                or data["seed"] in seen
                or data["route"] != protocol["route"]
            ):
                raise ValueError("receipt mismatch or seed collision")
            seen.add(data["seed"])
            groups.append(data)
        split[phase] = panels(groups, phase)
    cutoff = fit_gap(split["dev"])
    if cutoff != protocol["cutoff"]:
        raise ValueError("wrong dev threshold")
    return resample(split["holdout"], protocol["seed"], protocol["draws"], cutoff)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", required=True)
    parser.parse_args()
    pilot_report.main()
    simulation.main()
    tables.publish(check=True)
    protocol = PUBLIC / "confirmatory" / "protocol.json"
    if protocol.exists():
        if verify_experiment(protocol) != read(protocol.with_name("metrics.json")):
            raise SystemExit("Holdout differs from frozen receipts")
        print("Verified independent panel replay")
    else:
        print("Confirmed development receipts and synthetic policy checks only. Holdout pending.")


if __name__ == "__main__":
    main()
