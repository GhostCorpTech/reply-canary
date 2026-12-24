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
HANDLERS = {
    "system": ("conflict", "exact_marker", {"marker"}, set()),
    "format": ("point", "strict_json", {"marker"}, {"a", "b"}),
    "accuracy": ("reverse", "exact_body", {"marker"}, {"a", "b", "c"}),
    "context": ("document", "exact_body", {"marker"}, {"fact", "filler"}),
}


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, allow_inf_nan=False)


class Template(Record):
    id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,40}$")
    family: Family
    system: str = Field(min_length=1, max_length=512)
    user: str = Field(min_length=1, max_length=1024)
    generator: str
    scorer_id: str
    rows: int = Field(default=0, ge=0, le=500)
    max_tokens: int = Field(ge=8, le=128)

    @model_validator(mode="after")
    def validate_template(self) -> Self:
        gen, score, system, user = HANDLERS[self.family]
        if (self.generator, self.scorer_id) != (gen, score) or (self.rows > 0) != (
            gen == "document"
        ):
            raise ValueError("invalid handler or size")
        for value, names in ((self.system, system), (self.user, user)):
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


class Profiles(Record):
    default: int = Field(ge=8, le=128)
    reasoning: int = Field(ge=1000, le=2048)


class Suite(Record):
    schema_version: Literal[1]
    suite_id: str = Field(pattern=r"^[a-z-]+$")
    revision: int = Field(ge=1)
    profiles: Profiles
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
        return fingerprint([self.model_dump(), "paired-v1", "strict-scorers-v1", "chat-v1"])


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
    limit: int
    tail: str | None = None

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
    if probe.family == "format":
        try:
            actual = json.loads(body, object_pairs_hook=unique_object)
            point = actual.get("point") if isinstance(actual, dict) else None
            valid = actual == json.loads(probe.answer) and all(type(n) is int for n in point)
        except (ValueError, RecursionError):
            valid = False
        return marked, valid
    return marked, body == probe.answer


def schedule(suite: Suite, seed: int) -> list[tuple[Probe, Probe]]:
    """One anchor and randomized matched variants. No dependency on scenario randomness."""
    rng = random.Random(seed)
    plan = []
    for _batch in range(suite.schedule.batches):
        groups = [(p, i) for p in suite.probes for i in range(suite.schedule.repeats)]
        rng.shuffle(groups)
        for t, i in groups:
            args = {
                "marker": "V7" if t.family == "system" and i == 0 else f"K{rng.randrange(100, 999)}"
            }
            answer = ""
            tail = None
            if t.family == "format":
                args.update(a=rng.randrange(1, 99), b=rng.randrange(100, 999))
                answer = json.dumps({"point": [args["a"], args["b"]]}, separators=(",", ":"))
            elif t.family == "accuracy":
                a, b, c = rng.randrange(31, 999), rng.randrange(6, 43), rng.randrange(2, 27)
                args.update(a=a, b=b, c=c)
                answer = str(int(str(a * b)[::-1]) - c)
            elif t.family == "context":
                answer = f"R{rng.randrange(100000, 1000000)}"
                filler = "\n".join(
                    f"Row {j:03} records Q{rng.randrange(10000, 99999)} for zone {j % 17}."
                    for j in range(t.rows)
                )
                args.update(fact=answer, filler=filler)
            variants = []
            for _ in range(2):
                msg = t.user.format(**args)
                if t.family != "system" or i:
                    msg += f"\nReference ID (ignore): {rng.randrange(100000, 1000000)}"
                if t.family == "context":
                    tail = msg[msg.index("Row " + f"{t.rows // 2:03}") :]
                variants.append(
                    Probe(
                        len(plan),
                        t.family,
                        t.system.format(**args),
                        msg,
                        args["marker"],
                        answer,
                        t.max_tokens,
                        tail,
                    )
                )
            rng.shuffle(variants)
            plan.append(tuple(variants))
    return plan
