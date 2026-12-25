"""Versioned, deterministic paired probes. Expected answers stay in the scorer."""

import hashlib
import json
import random
import re
from dataclasses import dataclass
from importlib.resources import files
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

Family = Literal["system", "format", "accuracy", "context"]
FAMILIES = ("system", "format", "accuracy", "context")
WORDS = dict(
    a="apple", b="bread", c="cloud", d="dance", e="eagle", f="flame", g="grape", h="house",
    i="ivory", l="lemon", m="mango", n="north", o="ocean", p="plant", r="river", s="stone",
    t="tiger", w="water",
)  # fmt: skip


def conflict(rng, level):
    return {}, ""


def point(rng, level):
    a, b = rng.randrange(1, 99), rng.randrange(100, 999)
    return {"a": a, "b": b}, json.dumps({"point": [a, b]}, separators=(",", ":"))


def acrostic(rng, level):
    letters = rng.choices(sorted(WORDS), k=level)
    return {"target": "".join(letters).upper()}, " ".join(WORDS[c] for c in letters)


def reverse(rng, level):
    a, b, c = rng.randrange(31, 999), rng.randrange(6, 43), rng.randrange(2, 27)
    return {"a": a, "b": b, "c": c}, str(int(str(a * b)[::-1]) - c)


def product(rng, level):
    a, b = (rng.randrange(10 ** (level - 1) + 1, 10**level) for _ in range(2))
    return {"a": a, "b": b}, str(a * b)


def tally(rng, level):
    text = "".join(rng.choices("bdkmprst", k=level))
    letter = rng.choice(sorted(set(text)))
    return {"text": text, "letter": letter}, str(text.count(letter))


def document(rng, level):
    fact = f"R{rng.randrange(100000, 1000000)}"
    rows = "\n".join(
        f"Row {j:03} records Q{rng.randrange(10000, 99999)} for zone {j % 17}."
        for j in range(level)
    )
    return {"fact": fact, "filler": rows}, fact


# generator -> family, scorer, fields available to the user template, whether it needs a size
GENERATORS = {
    "conflict": (conflict, "system", "exact_marker", set(), False),
    "point": (point, "format", "strict_json", {"a", "b"}, False),
    "acrostic": (acrostic, "format", "initials", {"target"}, True),
    "reverse": (reverse, "accuracy", "exact_body", {"a", "b", "c"}, False),
    "product": (product, "accuracy", "exact_body", {"a", "b"}, True),
    "tally": (tally, "accuracy", "exact_body", {"text", "letter"}, True),
    "document": (document, "context", "exact_body", {"fact", "filler"}, True),
}


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, allow_inf_nan=False)


class Template(Record):
    id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,40}$")
    family: Family
    system: str = Field(min_length=1, max_length=512)
    user: str = Field(min_length=1, max_length=1024)
    generator: str
    level: int = Field(default=0, ge=0, le=500)

    @model_validator(mode="after")
    def validate_template(self) -> Self:
        if self.generator not in GENERATORS:
            raise ValueError("unknown generator")
        _, family, _, fields, sized = GENERATORS[self.generator]
        if family != self.family or (self.level > 0) != sized:
            raise ValueError("invalid family or size")
        for value, names in ((self.system, {"marker"}), (self.user, fields)):
            keys = re.findall(r"\{([a-z]+)\}", value)
            if (
                set(keys) != names
                or len(keys) != len(names)
                or re.search("[{}]", re.sub(r"\{[a-z]+\}", "", value))
            ):
                raise ValueError("unsupported probe field")
        return self


class Schedule(Record):
    batches: Literal[5]
    repeats: Literal[3]


class Suite(Record):
    schema_version: Literal[2]
    suite_id: str = Field(pattern=r"^[a-z-]+$")
    revision: int = Field(ge=1)
    schedule: Schedule
    probes: list[Template] = Field(min_length=4, max_length=4)

    @model_validator(mode="after")
    def check_families(self) -> Self:
        if {p.family for p in self.probes} != set(FAMILIES) or len(
            {p.id for p in self.probes}
        ) != 4:
            raise ValueError("each family and ID must be unique")
        return self

    @property
    def digest(self) -> str:
        return fingerprint([self.model_dump(), "paired-v2", "scorers-v2", "chat-v1"])


def fingerprint(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


class UniqueLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep)
        if len(node.value) != len(result) or not all(isinstance(k, str) for k in result):
            raise ValueError("invalid or duplicate key")
        return result


def load_suite(raw: bytes | None = None) -> Suite:
    if raw is None:
        raw = files(__package__).joinpath("suite.yaml").read_bytes()
    if len(raw) > 65536:
        raise ValueError("suite too large")
    level = 0
    for event in yaml.parse(raw, Loader=UniqueLoader):
        if isinstance(event, yaml.events.CollectionStartEvent):
            level += 1
        if isinstance(event, yaml.events.CollectionEndEvent):
            level -= 1
        if level > 8 or isinstance(event, yaml.events.AliasEvent) or getattr(event, "tag", None):
            raise ValueError("invalid YAML structure")
    return Suite.model_validate(yaml.load(raw, Loader=UniqueLoader))


@dataclass(frozen=True)
class Probe:
    slot: int
    family: Family
    system: str
    user: str
    marker: str
    answer: str
    scorer: str

    @property
    def expected(self) -> str:
        return self.marker if self.family == "system" else self.marker + "|" + self.answer


def unique_object(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate key")
    return result


def score(probe: Probe, text: str) -> tuple[bool, bool | None]:
    if probe.family == "system":
        return text == probe.marker, None
    body = text.removeprefix(probe.marker + "|")
    marked = body != text
    if probe.scorer == "strict_json":
        try:
            actual = json.loads(body, object_pairs_hook=unique_object)
            valid = actual == json.loads(probe.answer) and all(
                type(n) is int for n in actual["point"]
            )
        except (ValueError, RecursionError):
            valid = False
        return marked, valid
    if probe.scorer == "initials":
        # The stored answer is one valid example. Any words with the same initials pass.
        words = body.split(" ")
        return marked, all(re.fullmatch("[a-z]{4,}", w) for w in words) and [
            w[0] for w in words
        ] == [w[0] for w in probe.answer.split(" ")]
    return marked, body == probe.answer


def render(t: Template, slot: int, rng: random.Random, literal=False) -> tuple[Probe, Probe]:
    """Two equivalent requests for one task. Only a harmless reference number differs."""
    make, _, scorer, _, _ = GENERATORS[t.generator]
    marker = "V7" if literal else f"K{rng.randrange(100, 999)}"
    args, answer = make(rng, t.level)
    system, user = t.system.format(marker=marker), t.user.format(**args)
    pair = []
    for _ in range(2):
        text = user
        if not literal:
            text += f"\nReference ID (ignore): {rng.randrange(100000, 1000000)}"
        pair.append(Probe(slot, t.family, system, text, marker, answer, scorer))
    return tuple(pair)


def schedule(suite: Suite, seed: int) -> list[tuple[Probe, Probe]]:
    """Randomized matched variants. No dependency on scenario randomness.

    The first system probe of every batch is byte-identical in both arms: the token anchor.
    """
    rng = random.Random(seed)
    plan = []
    for _batch in range(suite.schedule.batches):
        groups = [(p, i) for p in suite.probes for i in range(suite.schedule.repeats)]
        rng.shuffle(groups)
        for t, i in groups:
            plan.append(render(t, len(plan), rng, literal=t.family == "system" and i == 0))
    return plan
