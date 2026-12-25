"""Choose a stopping rule on synthetic pairs before spending anything on real ones."""

import argparse
import json

import numpy as np

from reply_canary.detector import LIMIT, SIGNALS

from . import stats
from .pool import ROOT, write_json

PATHS = 4000
SEED = 58023
OUTPUT = ROOT / "simulation" / "results.json"
FAMILY = np.tile(np.repeat(np.arange(4), 3), 5)
SCENARIOS = {
    "control": {},
    "control-lossy": {"loss": 0.03},
    "drop-10": {"share": 0.1},
    "drop-30": {"share": 0.3},
    "drop-100": {"share": 1.0},
    "drop-30-lossy": {"share": 0.3, "loss": 0.03},
    "broken-symmetry": {"sticky": True},
}


def synth(rng, paths, share=0.0, loss=0.0, sticky=False):
    """Pairs with a system marker that B loses in a given share of requests.

    Input tokens take one of two routes at random, as the live endpoint does. The sticky variant
    pins each arm to a route for a whole run and so breaks the assumption behind the test.
    """
    side = (paths, LIMIT, 2)
    marker = rng.random(side) > 0.02
    marker[:, :, 1] &= rng.random((paths, LIMIT)) >= share
    task = rng.random(side) > 0.2
    task[:, FAMILY == 0] = True
    route = rng.random(side) < 0.5
    if sticky:
        route[:] = rng.random((paths, 1, 2)) < 0.5
    tokens = 38 * route + rng.integers(-1, 2, side)
    valid = (rng.random(side) >= loss).all(axis=2)

    def sign(values):
        return np.sign(values[:, :, 1].astype(int) - values[:, :, 0])

    x = np.zeros((paths, LIMIT, len(SIGNALS)), dtype=np.int8)
    x[:, :, 0] = sign(tokens)
    x[:, :, 1] = sign(marker)
    for i in (1, 2, 3):
        x[:, FAMILY == i, i + 1] = sign(task)[:, FAMILY == i]
    x[:, :, 5] = sign(marker & task)
    return x * valid[:, :, None], valid


def simulate(paths=PATHS, seed=SEED):
    rng = np.random.default_rng(seed)
    cutoff = stats.fit_gap(synth(rng, paths)[0])
    family = np.broadcast_to(FAMILY, (paths, LIMIT))
    results = {}
    for name, options in SCENARIOS.items():
        x, valid = synth(rng, paths, **options)
        ok = stats.coverage(valid, family)
        results[name] = {
            rule: stats.describe(stats.stop(hits, ok))
            for rule, hits in stats.rules(x, cutoff, rng).items()
        }
    return {
        "source": "synthetic",
        "seed": seed,
        "paths": paths,
        "gap_cutoff": cutoff,
        "results": results,
    }


def main(check=None):
    if check is None:
        parser = argparse.ArgumentParser()
        parser.add_argument("--check", action="store_true")
        check = parser.parse_args().check
    fresh = simulate()
    if check:
        if json.loads(OUTPUT.read_text(encoding="utf-8")) != fresh:
            raise SystemExit("Simulation differs from the committed results")
    else:
        write_json(OUTPUT, fresh)


if __name__ == "__main__":
    main()
