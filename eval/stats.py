"""Vectorized stopping rules shared by the simulation and the replay of real answers.

A path is one full check: sixty pairs, six signs per pair. Every rule sees the same paths and
only the batches that were closed at each of its five looks.
"""

import math

import numpy as np

from reply_canary.detector import (
    BATCH,
    BETS,
    LIMIT,
    MIN_FAMILY,
    MIN_PAIRS,
    SIGNALS,
    THRESHOLD,
    WEIGHTS,
)
from reply_canary.probes import FAMILIES

LOOKS = LIMIT // BATCH
CALLS = tuple(2 * BATCH * (i + 1) for i in range(LOOKS))
MISSED, INCONCLUSIVE = 0, -1
JOINT = SIGNALS.index("joint")
SHARES = np.array([WEIGHTS[s] for s in SIGNALS]) / sum(WEIGHTS.values())


def counts(x):
    """Cumulative wins of B and wins of A at each look."""
    blocks = x.reshape(len(x), LOOKS, BATCH, x.shape[-1])
    up = (blocks > 0).sum(axis=2).cumsum(axis=1)
    down = (blocks < 0).sum(axis=2).cumsum(axis=1)
    return up, down


def evidence(x, bets=BETS):
    up, down = counts(x)
    return sum(np.exp(up * np.log1p(b) + down * np.log1p(-b)) for b in bets) / len(bets)


def coverage(valid, family):
    """True while every batch so far kept enough usable pairs."""
    v = valid.reshape(len(valid), LOOKS, BATCH)
    f = family.reshape(len(family), LOOKS, BATCH)
    ok = v.sum(axis=2) >= MIN_PAIRS
    for i in range(len(FAMILIES)):
        ok &= (v & (f == i)).sum(axis=2) >= MIN_FAMILY
    return np.logical_and.accumulate(ok, axis=1)


def stop(hits, ok):
    """Calls sent when the rule first fired, or why it never did."""
    fired = hits & ok
    calls = np.array(CALLS)[fired.argmax(axis=1)]
    lost = np.where(ok.all(axis=1), MISSED, INCONCLUSIVE)
    return np.where(fired.any(axis=1), calls, lost)


def joint_gap(x):
    """Share of tasks gained or lost by B so far, the number a dashboard would show."""
    up, down = counts(x[:, :, [JOINT]])
    return np.abs(up - down)[:, :, 0] / (BATCH * np.arange(1, LOOKS + 1))


def fit_gap(null):
    """Smallest alert level whose false alarm rate over all looks stays within one percent."""
    peaks = np.sort(joint_gap(null).max(axis=1))
    return float(peaks[math.ceil(0.99 * len(peaks)) - 1])


def flips(x, rng, copies):
    """Null paths: swap A and B in random pairs, all signals of a pair together."""
    signs = rng.choice(np.array([-1, 1], dtype=np.int8), (copies, len(x), LIMIT, 1))
    return (signs * x[None]).reshape(-1, LIMIT, x.shape[-1])


def binomial_table(alpha):
    """critical[n] = wins needed for a two-sided exact sign test at level alpha."""
    table = []
    for n in range(LIMIT + 1):
        tail, k = 0.0, n + 1
        while k > 0 and 2 * (tail + math.comb(n, k - 1) / 2**n) <= alpha:
            k -= 1
            tail += math.comb(n, k) / 2**n
        table.append(k)
    return np.array(table)


def peeking(x, alpha=0.05):
    """The tempting mistake: an ordinary p < 0.05 on every signal after every batch."""
    up, down = counts(x)
    return (np.maximum(up, down) >= binomial_table(alpha)[up + down]).any(axis=2)


def permutation(x, rng, copies=999):
    """Strong fixed-size rival: paired max-statistic permutation test, one look at the end."""
    signs = np.vstack(
        [np.ones((1, LIMIT)), rng.choice([-1.0, 1.0], (copies, LIMIT))], dtype=np.float32
    )
    hits = np.zeros((len(x), LOOKS), dtype=bool)
    for start in range(0, len(x), 256):
        part = x[start : start + 256].astype(np.float32)
        scale = np.sqrt(np.maximum(1, np.abs(part).sum(axis=1)))
        top = (np.abs(np.einsum("cp,nps->ncs", signs, part, optimize=True)) / scale[:, None]).max(
            axis=2
        )
        hits[start : start + 256, -1] = (top >= top[:, :1] - 1e-6).sum(axis=1) * 100 <= copies + 1
    return hits & (np.abs(x).sum(axis=(1, 2)) > 0)[:, None]


def rules(x, cutoff, rng):
    e = evidence(x)
    behavior = np.concatenate([np.ones_like(e[:, :, :1]), e[:, :, 1:]], axis=2)
    found = {
        "all": e @ SHARES >= THRESHOLD,
        "behavior": behavior @ SHARES >= THRESHOLD,
        "gap": joint_gap(x) > cutoff,
        "permutation": permutation(x, rng),
        "peeking": peeking(x),
    }
    for i, name in enumerate(SIGNALS):
        found["only-" + name] = e[:, :, i] >= THRESHOLD
    return found


def curve(stops):
    """Detections among all started checks at 24, 48, 72, 96 and 120 calls."""
    return [int(((stops > 0) & (stops <= c)).sum()) for c in CALLS]


def n80(shares):
    return next((c for c, s in zip(CALLS, shares, strict=True) if s >= 0.8 - 1e-12), None)


def describe(stops):
    hits = curve(stops)
    return {
        "paths": len(stops),
        "detected_by": hits,
        "n80": n80([h / len(stops) for h in hits]),
        "inconclusive": int((stops == INCONCLUSIVE).sum()),
    }


def exact_upper(k, n, alpha=0.05):
    """One-sided Clopper-Pearson upper bound for k events in n independent trials."""
    if k >= n:
        return 1.0
    low, high = k / n, 1.0
    for _ in range(60):
        p = (low + high) / 2
        cdf = math.fsum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k + 1))
        low, high = (p, high) if cdf > alpha else (low, p)
    return high


def exact_interval(k, n, alpha=0.05):
    upper = exact_upper(k, n, alpha / 2)
    return [1 - exact_upper(n - k, n, alpha / 2), upper]
