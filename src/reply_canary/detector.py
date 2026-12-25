"""Pure blind decision for a prefix of closed batches."""

from collections import Counter
from math import exp, fsum, log1p
from typing import Literal

from pydantic import Field, model_validator

from .probes import FAMILIES, Family, Record, fingerprint

BATCH = 12
LIMIT = 60
REPEATS = 3
MIN_PAIRS = 8
MIN_FAMILY = 1
SIGNALS = ("tokens", "marker", "format", "accuracy", "context", "joint")
BETS = (-0.9, 0.9)
# The marker is asked for in every probe and is the cleanest sign of a touched system prompt.
WEIGHTS = {"tokens": 1, "marker": 3, "format": 1, "accuracy": 1, "context": 1, "joint": 1}
THRESHOLD = 100
POLICY = {
    "schema": 2,
    "bets": BETS,
    "weights": WEIGHTS,
    "threshold": THRESHOLD,
    "looks": [12, 24, 36, 48, 60],
    "missing": "tie",
    "coverage": [MIN_PAIRS, MIN_FAMILY],
    "token_zone": 0,
}


class Outcome(Record):
    marker: bool
    task: bool | None
    tokens: int | None = Field(ge=0, le=100_000_000)

    @property
    def success(self):
        return self.marker and self.task is not False


class Pair(Record):
    slot: int = Field(ge=0, lt=LIMIT)
    family: Family
    a: Outcome
    b: Outcome

    @model_validator(mode="after")
    def applicable(self):
        if any((obs.task is None) != (self.family == "system") for obs in (self.a, self.b)):
            raise ValueError("invalid task coverage")
        return self

    def differences(self):
        return {
            "tokens": None
            if self.a.tokens is None or self.b.tokens is None
            else self.b.tokens - self.a.tokens,
            "marker": int(self.b.marker) - int(self.a.marker),
            "joint": int(self.b.success) - int(self.a.success),
            **{
                family: int(self.b.task) - int(self.a.task) if self.family == family else None
                for family in FAMILIES[1:]
            },
        }


class Prefix(Record):
    """Closed batches plus the pairs that survived in them. Lost pairs are simply absent."""

    version: Literal[2] = 2
    profile: Literal["all", "behavior"] = "all"
    closed: int = Field(default=0, ge=0, le=LIMIT // BATCH)
    pairs: list[Pair] = Field(max_length=LIMIT)


def signs(pair: Pair, profile: str = "all"):
    values = pair.differences()
    if profile == "behavior":
        values["tokens"] = None
    elif values["tokens"] is None:
        raise ValueError("missing prompt tokens")
    return {k: (v > 0) - (v < 0) for k, v in values.items() if v is not None}


def e_value(up: int, down: int) -> float:
    return fsum(exp(up * log1p(bet) + down * log1p(-bet)) for bet in BETS) / len(BETS)


def describe(stats, keys):
    signals = {}
    total = sum(WEIGHTS[key] for key in keys)
    for key in keys:
        freq = stats[key]
        e = e_value(freq[1], freq[-1])
        signals[key] = {
            "up": freq[1],
            "down": freq[-1],
            "ties": freq[0],
            "observed": freq.total(),
            "e": e,
            "contribution": e * WEIGHTS[key] / total,
        }
    return signals, fsum(signal["contribution"] for signal in signals.values())


def covered(families: Counter) -> bool:
    """Enough usable pairs in one batch to keep scoring. Too many losses end the check."""
    return families.total() >= MIN_PAIRS and all(families[f] >= MIN_FAMILY for f in FAMILIES)


def decide(
    pairs: list[Pair], closed: int, profile: str = "all", only: tuple[str, ...] = SIGNALS
) -> dict:
    """Optional subsets are for predeclared offline ablations only."""
    if not 0 <= closed <= LIMIT // BATCH or not only or profile not in ("all", "behavior"):
        raise ValueError("invalid plan")
    slots = [p.slot for p in pairs]
    if slots != sorted(set(slots)) or (slots and slots[-1] >= closed * BATCH):
        raise ValueError("out of order, duplicate or open slot")
    stats = {k: Counter() for k in SIGNALS}
    verdict = reason = None
    first = []
    history = []
    for look in range(closed):
        if verdict:
            raise ValueError("history past first stop")
        batch = [p for p in pairs if p.slot // BATCH == look]
        families = Counter(p.family for p in batch)
        if any(n > REPEATS for n in families.values()):
            raise ValueError("unbalanced probes")
        for pair in batch:
            for key, x in signs(pair, profile).items():
                stats[key][x] += 1
        signals, e = describe(stats, only)
        history.append(e)
        if not covered(families):
            verdict, reason = "inconclusive", "coverage"
        elif e >= THRESHOLD:
            verdict, reason = "changed", "threshold"
            first = [k for k, d in signals.items() if d["contribution"] >= THRESHOLD] or [
                "combined"
            ]
        elif look + 1 == LIMIT // BATCH:
            verdict, reason = "no_difference_detected", "complete"
    signals, e = describe(stats, only)
    return {
        "verdict": verdict,
        "reason": reason or "continue",
        "next": [] if verdict else list(range(closed * BATCH, (closed + 1) * BATCH)),
        "e": e,
        "threshold": THRESHOLD,
        "first": first,
        "history": history,
        "signals": signals,
        "policy_digest": fingerprint([POLICY, profile, only]),
    }


def step(prefix: Prefix) -> dict:
    return decide(prefix.pairs, prefix.closed, prefix.profile)
