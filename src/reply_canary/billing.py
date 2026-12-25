"""Integer nanodollars. Reserve *before* dispatch, even if a response gets lost."""

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from pydantic import Field, model_validator

from .probes import Record

NANO = 10**9


def money(raw: str) -> int:
    try:
        d = Decimal(raw)
        if not d.is_finite() or not 0 < d <= 100000 or d * NANO != int(d * NANO):
            raise ValueError
        return int(d * NANO)
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("invalid dollar cap") from None


class Usage(Record):
    prompt: int = Field(ge=0, le=10**8)
    completion: int = Field(ge=0, le=10**8)
    cached: int | None = Field(default=None, ge=0)
    reasoning: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def check_cache(self):
        if (self.cached or 0) > self.prompt:
            raise ValueError("cached must be a subset of prompt")
        return self


@dataclass(frozen=True)
class Tariff:
    # nanodollars per token. Input bound includes injected and cached input.
    input_rate: int
    output_rate: int
    cache_rate: int
    input_bound: int
    output_limit: int

    def __post_init__(self):
        if any(type(n) is not int or n > 100_000_000 for n in vars(self).values()) or not (
            0 <= self.cache_rate <= self.input_rate
            and min(self.input_rate, self.output_rate, self.input_bound, self.output_limit) > 0
        ):
            raise ValueError("invalid tariff")

    @property
    def reserve(self):
        return self.input_bound * self.input_rate + self.output_limit * self.output_rate

    def bill(self, usage: Usage | None) -> int | None:
        if usage is None or (usage.cached is None and self.input_rate != self.cache_rate):
            return None
        return self.upper(usage) - (usage.cached or 0) * (self.input_rate - self.cache_rate)

    def settle(self, usage: Usage | None, resent: int) -> int | None:
        """Exact price, or nothing when an abandoned attempt may have been billed too."""
        return None if resent else self.bill(usage)

    def ceiling(self, usage: Usage | None, resent: int) -> int:
        return (self.upper(usage) if usage else self.reserve) + resent * self.reserve

    def upper(self, u: Usage) -> int:
        return u.prompt * self.input_rate + u.completion * self.output_rate


LUNA = Tariff(13, 66, 1, 8192, 1024)


class Halt(Exception):
    """Only public reason codes travel through this exception."""


@dataclass
class Meter:
    cap: int
    sent: dict[str, int] = field(default_factory=lambda: {"A": 0, "B": 0})
    completed: int = 0
    known: int = 0
    unknown: int = 0
    held: int = 0
    prompt: int = 0
    completion: int = 0
    cached: int = 0
    latency_ms: int = 0
    resent: int = 0
    fault: str | None = None
    _open: dict[tuple[int, str], int] = field(default_factory=dict)
    _started: set = field(default_factory=set)

    def reserve(self, entries):
        amount = sum(entries.values())
        if self.fault:
            raise Halt(self.fault)
        if self.known + self.held + amount > self.cap:
            raise Halt("budget")
        if self._open or self._started.intersection(entries):
            raise Halt("duplicate")
        self._open.update(entries)
        self.held += amount

    def start(self, k):
        if self.fault or k in self._started or k not in self._open or self.sent[k[1]] >= 60:
            raise Halt(self.fault or "duplicate")
        self._started.add(k)
        self.sent[k[1]] += 1

    def finish(self, k, price: Tariff, usage: Usage | None, elapsed: int, resent: int = 0):
        reserved = self._open.pop(k)
        value = price.settle(usage, resent)
        self.resent += resent
        self.completed += 1
        self.latency_ms += elapsed
        if usage:
            self.prompt += usage.prompt
            self.completion += usage.completion
            self.cached += usage.cached or 0
        if value is None:
            # The exact price is out of reach: a lost reply, an abandoned attempt, no cache count.
            self.unknown += 1
            self.held += price.ceiling(usage, resent) - reserved
        else:
            self.held -= reserved
            self.known += value
        if usage and (
            price.ceiling(usage, resent) > reserved
            or usage.prompt > price.input_bound
            or usage.completion > price.output_limit
        ):
            self.fault = "reservation_exceeded"
        return value

    def close(self):
        for k, r in self._open.items():
            if k in self._started:
                self.unknown += 1
            else:
                self.held -= r
        self._open.clear()

    def summary(self):
        return {
            "known_nano_usd": self.known,
            "unknown_calls": self.unknown,
            "held_nano_usd": self.held,
            "total_usd": None if self.unknown else f"{Decimal(self.known) / NANO:.9f}",
            "prompt_tokens": self.prompt,
            "completion_tokens": self.completion,
            "cached_tokens": self.cached,
            "sum_latency_ms": self.latency_ms,
            "resent": self.resent,
        }
