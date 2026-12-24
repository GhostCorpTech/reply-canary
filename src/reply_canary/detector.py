"""Pure blind decision for a closed prefix of balanced pairs."""

from collections import Counter
from math import exp, fsum, log1p
from typing import Literal

from pydantic import Field, model_validator

from .probes import FAMILIES, Family, Record, fingerprint

BATCH = 12
LIMIT = 60
SIGNALS = ("tokens", "marker", "format", "accuracy", "context", "joint")
BETS = (-0.95, -0.5, 0.5, 0.95)
THRESHOLD = 100
POLICY = {
    "schema": 1,
    "bets": BETS,
    "weights": "equal",
    "threshold": THRESHOLD,
    "looks": [12, 24, 36, 48, 60],
    "missing": "strict",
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
    version: Literal[1] = 1
    profile: Literal["all", "behavior"] = "all"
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
    for key in keys:
        freq = stats[key]
        e = e_value(freq[1], freq[-1])
        signals[key] = {
            "up": freq[1],
            "down": freq[-1],
            "ties": freq[0],
            "observed": freq.total(),
            "e": e,
            "contribution": e / len(keys),
        }
    return signals, fsum(signal["contribution"] for signal in signals.values())


def decide(pairs: list[Pair], profile: str = "all", only: tuple[str, ...] = SIGNALS) -> dict:
    """Optional subsets are for predeclared offline ablations only."""
    if len(pairs) % BATCH or len(pairs) > LIMIT or not only or profile not in ("all", "behavior"):
        raise ValueError("invalid plan")
    stats = {k: Counter() for k in SIGNALS}
    verdict = None
    first = []
    history = []
    for start in range(0, len(pairs), BATCH):
        if verdict:
            raise ValueError("history past first stop")
        batch = pairs[start : start + BATCH]
        if Counter(p.family for p in batch) != {f: 3 for f in FAMILIES}:
            raise ValueError("unbalanced probes")
        for i, pair in enumerate(batch, start):
            if pair.slot != i:
                raise ValueError("out of order or duplicate")
            for key, x in signs(pair, profile).items():
                stats[key][x] += 1
        signals, e = describe(stats, only)
        history.append(e)
        if e >= THRESHOLD:
            verdict = "changed"
            first = [k for k, d in signals.items() if d["contribution"] >= THRESHOLD] or [
                "combined"
            ]
        elif start + BATCH == LIMIT:
            verdict = "no_difference_detected"
    signals, e = describe(stats, only)
    return {
        "verdict": verdict,
        "reason": "threshold" if first else "complete" if verdict else "continue",
        "next": [] if verdict else list(range(len(pairs), len(pairs) + BATCH)),
        "e": e,
        "threshold": THRESHOLD,
        "first": first,
        "history": history,
        "signals": signals,
        "policy_digest": fingerprint([POLICY, profile, only]),
    }


def step(prefix: Prefix) -> dict:
    return decide(prefix.pairs, prefix.profile)
