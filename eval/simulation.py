"""Seeded policy checks, with synthetic environments separated from endpoint results."""

import argparse
import json
from pathlib import Path

import numpy as np

from reply_canary.detector import BATCH, BETS, LIMIT, SIGNALS, THRESHOLD
from reply_canary.probes import fingerprint

SAMPLES = 4000
SEED = 58023
STEP_CALLS = np.arange(2 * BATCH, 2 * LIMIT + 1, 2 * BATCH)
OUTPUT = Path("eval/evidence/simulation.json")


def evidence(x, bets=BETS):
    """Vectorized equivalent of the scalar process at the five allowed looks."""
    up = (x > 0).reshape(len(x), 5, BATCH, -1).sum(axis=2).cumsum(axis=1)
    down = (x < 0).reshape(len(x), 5, BATCH, -1).sum(axis=2).cumsum(axis=1)
    return sum(np.exp(up * np.log1p(t) + down * np.log1p(-t)) for t in bets) / len(bets)


def synth(rng, n, p, sticky=False):
    # Synthetic paired outcomes with correlated marker, task and joint scores.
    sides = rng.random((n, LIMIT, 2, 2))
    marker = sides[:, :, :, 0] > 0.025
    tasks = sides[:, :, :, 1] > 0.22
    family = np.tile(np.repeat(np.arange(4), 3), 5)
    tasks[:, family == 0] = True
    noise = rng.integers(-4, 5, size=(n, LIMIT, 2))
    mask = rng.random((n, LIMIT)) < p
    marker[:, :, 1] &= ~mask
    x = np.zeros((n, LIMIT, len(SIGNALS)), dtype=np.int8)
    x[:, :, 0] = np.sign(noise[:, :, 1] - noise[:, :, 0])
    x[:, :, 1] = marker[:, :, 1].astype(int) - marker[:, :, 0]
    for j in range(1, 4):
        x[:, family == j, j + 1] = (tasks[:, :, 1].astype(int) - tasks[:, :, 0])[:, family == j]
    ok = marker & tasks
    x[:, :, -1] = ok[:, :, 1].astype(int) - ok[:, :, 0]
    if sticky:
        # Valid marginal symmetry, but one persistent sign per entire run.
        x[:, :, 0] = rng.choice([-1, 1], (n, 1))
    return x


def stops(x):
    crossed = x >= THRESHOLD
    return np.where(crossed.any(axis=1), STEP_CALLS[crossed.argmax(axis=1)], 121)


def describe(q):
    hits = [int((q <= n).sum()) for n in STEP_CALLS]
    return {
        "detections": hits,
        "n80": next(
            (int(n) for n, h in zip(STEP_CALLS, hits, strict=True) if h >= 0.8 * len(q)), None
        ),
        "missed": int((q > 120).sum()),
        "mean_calls": round(float(np.minimum(120, q).mean()), 4),
    }


def simulate(count=SAMPLES, seed=SEED):
    rng = np.random.default_rng(seed)
    calibration = synth(rng, count, 0)

    def naive(z):
        return np.abs(z[:, :, -1].reshape(len(z), 5, BATCH).sum(axis=2).cumsum(axis=1))

    # One integer threshold, calibrated against the maximum over the entire control.
    maximum = naive(calibration).max(axis=1)
    cutoff = next(x for x in range(1, LIMIT + 2) if np.mean(maximum >= x) <= 0.01)
    out = {}
    for name, p in [
        ("aa", 0),
        ("drop-10", 0.1),
        ("drop-30", 0.3),
        ("drop-100", 1),
        ("asymmetric-cache-stress", 0),
    ]:
        x = synth(rng, count, p, sticky=name.endswith("stress"))
        e = evidence(x)
        events = {
            "mixture": stops(e.mean(axis=2)),
            "behavior": stops((1 + e[:, :, 1:].sum(axis=2)) / 6),
            "single-0.5": stops(evidence(x, (-0.5, 0.5)).mean(axis=2)),
            "joint-gap": stops((naive(x) >= cutoff) * 100),
            "unsafe-max": stops(e.max(axis=2)),
        }
        for j, k in enumerate(SIGNALS):
            events[k] = stops(e[:, :, j])
        out[name] = {k: describe(v) for k, v in events.items()}
    return {
        "source": "synthetic policy design",
        "trials": count,
        "seed": seed,
        "naive_cutoff": cutoff,
        "bets": BETS,
        "checksum": fingerprint(out),
        "results": out,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    output = json.dumps(simulate(), indent=2, sort_keys=True) + "\n"
    if args.check:
        if OUTPUT.read_text(encoding="utf-8") != output:
            raise SystemExit("Synthetic policy check failed")
    else:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(output, encoding="utf-8")


if __name__ == "__main__":
    main()
