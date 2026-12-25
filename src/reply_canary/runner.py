"""One execution path for paired live calls, local examples and historical checks."""

import asyncio
import json
import os
import secrets
import tempfile
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from pydantic import Field

from .billing import Halt, Meter
from .detector import BATCH, LIMIT, Outcome, Pair, Prefix, covered, step
from .probes import Record, fingerprint, load_suite, schedule, score, unique_object
from .transport import AUTH_ERRORS, Draft


class Reference(Record):
    version: Literal[2]
    suite_digest: str
    seed: int = Field(ge=0, lt=2**63)
    started: int
    finished: int
    origin: Literal["offline", "live"]
    observations: list[Outcome | None] = Field(min_length=LIMIT, max_length=LIMIT)
    original_nano_usd: int | None = Field(ge=0)
    checksum: str

    def validate_for(self, suite, offline):
        if self.suite_digest != suite.digest or (self.origin == "offline") != offline:
            raise ValueError("incompatible reference")
        if self.started > self.finished or self.finished > time.time() + 1:
            raise ValueError("invalid timestamps")
        if self.checksum != fingerprint(self.model_dump(exclude={"checksum"})):
            raise ValueError("invalid checksum")
        for (a, _), o in zip(schedule(suite, self.seed), self.observations, strict=True):
            if o is not None:
                Pair(slot=a.slot, family=a.family, a=o, b=o)
        return time.time() - self.finished


def read_reference(path):
    if Path(path).stat().st_size > 100_000:
        raise ValueError("invalid reference")
    return Reference.model_validate(
        json.loads(Path(path).read_bytes(), object_pairs_hook=unique_object)
    )


def write_reference(path, ref):
    dest = Path(path)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as temp:
        temp.write(ref.model_dump_json(indent=2).encode())
        temp.flush()
        os.fsync(temp.fileno())
    try:
        os.replace(temp.name, dest)
    finally:
        if Path(temp.name).is_file():
            os.unlink(temp.name)


class Recorder(Protocol):
    def reserve(self, entries: dict): ...
    def start(self, k: tuple): ...
    def finish(self, k, usage, cost, elapsed, error, resent): ...


async def local_step(prefix: Prefix):
    return step(prefix)


async def ignore_event(event, payload):
    pass


def halts(group):
    """Flatten nested task groups. A refusal inside one pair surfaces two levels deep."""
    for e in group.exceptions:
        if isinstance(e, BaseExceptionGroup):
            yield from halts(e)
        else:
            yield str(e)


@dataclass
class Route:
    endpoint: object
    draft: Draft


def direct(endpoint, probe):
    return Route(endpoint, Draft.original(probe))


def observation(probe, ans):
    marker, task = score(probe, ans.text)
    return Outcome(marker=marker, task=task, tokens=ans.usage.prompt if ans.usage else None)


class Run:
    def __init__(
        self,
        a,
        b,
        *,
        budget_nano: int,
        seed=None,
        suite=None,
        batches=5,
        profile="all",
        observe=ignore_event,
        judge=local_step,
        route=direct,
        recorder: Recorder | None = None,
        deadline=60,
    ):
        if (
            type(budget_nano) is not int
            or budget_nano <= 0
            or type(batches) is not int
            or not 1 <= batches <= 5
            or profile not in ("all", "behavior")
        ):
            raise ValueError("invalid plan")
        self.suite = suite or load_suite()
        self.a, self.b = a, b
        self.seed = secrets.randbits(62) if seed is None else seed
        if type(self.seed) is not int or not 0 <= self.seed < 2**63:
            raise ValueError("invalid seed")
        self.slots = schedule(self.suite, self.seed)
        self.id = secrets.token_hex(8)
        self.meter = Meter(budget_nano)
        self.batches, self.profile, self.deadline = batches, profile, deadline
        self.observe, self.judge, self.route, self.recorder = observe, judge, route, recorder
        self.mode = "compare" if a and b else "baseline" if a else "check"
        self.offline = all(ep.offline for ep in (a, b) if ep)
        self.faults = Counter()
        self.pairs = []
        self.ref = []
        self.rows = []
        self.warnings = []
        self.history = None
        self.decision = step(Prefix(profile=profile, pairs=[]))
        self.armed = False

    async def call(self, k, probe, route):
        endpoint = route.endpoint
        async with endpoint.gate:
            self.meter.start(k)
            if self.recorder:
                self.recorder.start(k)
            answer = await endpoint.request(probe, route.draft)
            cost = self.meter.finish(k, endpoint.tariff, answer.usage, answer.ms, answer.resent)
            if answer.error in AUTH_ERRORS:
                self.meter.fault = answer.error
            if self.recorder:
                self.recorder.finish(k, answer.usage, cost, answer.ms, answer.error, answer.resent)
            return answer

    async def batch(self, start):
        routes = {}
        for slot in range(start, start + BATCH):
            a, b = self.slots[slot]
            if self.a:
                routes[(slot, "A")] = (a, direct(self.a, a))
            if self.b:
                routes[(slot, "B")] = (b, self.route(self.b, b))
        reserves = {
            k: max(r.endpoint.reserve, getattr(self, "uniform_reserve", 0))
            for k, (_, r) in routes.items()
        }
        self.meter.reserve(reserves)
        if self.recorder:
            if hasattr(self.recorder, "prices"):
                self.recorder.prices.update({k: r.endpoint.tariff for k, (_, r) in routes.items()})
            self.recorder.reserve(reserves)
        pending = []
        gate = asyncio.Semaphore(12)

        async def pair(i):
            a, b = self.slots[i]
            event = {"slot": i, "family": a.family, "request": a.user, "arms": {}}
            async with gate:
                keys = [(i, arm) for arm in ("A", "B") if (i, arm) in routes]
                if (self.seed >> (i % 61)) & 1:
                    keys.reverse()
                async with asyncio.TaskGroup() as group:
                    tasks = {k: group.create_task(self.call(k, *routes[k])) for k in keys}
                observations = {}
                if self.history and self.history.observations[i]:
                    observations["A"] = self.history.observations[i]
                for k, task in tasks.items():
                    ans = task.result()
                    probe = routes[k][0]
                    arm = k[1]
                    data = {
                        "error": ans.error,
                        "text": ans.text[:240],
                        "clipped": len(ans.text) > 240,
                        "ms": ans.ms,
                        "resent": ans.resent,
                    }
                    if not ans.error and not ans.usage and self.profile == "all":
                        data["error"] = "no_usage"
                    if data["error"]:
                        self.faults[(arm, data["error"])] += 1
                    else:
                        obs = observation(probe, ans)
                        observations[arm] = obs
                        data.update(obs.model_dump())
                    event["arms"][arm] = data
                if self.mode == "baseline":
                    if "A" in observations:
                        pending.append((i, observations["A"]))
                elif len(observations) == 2:
                    pending.append(
                        (i, Pair(slot=i, family=a.family, a=observations["A"], b=observations["B"]))
                    )
                await self.observe("pair_completed", event)

        try:
            async with asyncio.TaskGroup() as tg:
                for i in range(start, start + BATCH):
                    tg.create_task(pair(i))
        except* Halt as ex:
            if not self.meter.fault:
                self.meter.fault = next(halts(ex))
        if self.meter.fault:
            raise Halt(self.meter.fault)
        found = dict(pending)
        if self.mode == "baseline":
            if not covered(Counter(self.slots[i][0].family for i in found)):
                raise Halt("coverage")
            self.ref.extend(found.get(i) for i in range(start, start + BATCH))
            return
        self.pairs.extend(found[i] for i in sorted(found))
        closed = start // BATCH + 1
        self.decision = await self.judge(
            Prefix(profile=self.profile, closed=closed, pairs=self.pairs)
        )
        await self.observe("batch_scored", {"pairs": len(self.pairs), **self.decision})

    def report(self, reason):
        d = self.decision
        technical = reason in (
            "auth",
            "balance",
            "reservation_exceeded",
            "technical",
            "detector_unavailable",
            "provider_failed",
            "revoked",
        )
        verdict = None if technical or self.mode == "baseline" else d["verdict"] or "inconclusive"
        status = (
            "failed"
            if technical or (self.mode == "baseline" and len(self.ref) != LIMIT)
            else "completed"
        )
        used = len(self.pairs) or len(self.ref)
        return {
            "schema_version": 1,
            "mode": self.mode,
            "evidence_source": "offline" if self.offline else "live",
            "comparison": "historical" if self.history else "concurrent" if self.b else "reference",
            "suite_digest": self.suite.digest,
            "policy_digest": d["policy_digest"],
            "profile": self.profile,
            "status": status,
            "verdict": verdict,
            "reason": reason,
            "calls": {
                **self.meter.sent,
                "completed": self.meter.completed,
                "known": self.meter.completed - self.meter.unknown,
                "unknown": self.meter.unknown,
                "from_reference": used if self.history else 0,
            },
            "pairs": len(self.pairs),
            "coverage": dict(Counter(p.family for p in self.pairs)),
            "signals": d["signals"],
            "stop": {
                "e": d["e"],
                "threshold": d["threshold"],
                "history": d["history"],
                "first": d["first"],
            },
            "cost": self.meter.summary(),
            "warnings": self.warnings,
            "diagnostic_id": self.id,
            "provider_errors": {
                arm: {code: n for (a, code), n in self.faults.items() if arm == a}
                for arm in ("A", "B")
            },
        }

    async def execute(self):
        if self.armed:
            raise ValueError("one execution per plan")
        self.armed = True
        reason = "plan_limit"
        try:
            async with asyncio.timeout(self.deadline):
                for batch in range(self.batches):
                    await self.batch(batch * BATCH)
                    if self.mode == "baseline" and len(self.ref) == LIMIT:
                        reason = "saved"
                        break
                    if self.decision["verdict"]:
                        reason = self.decision["reason"]
                        break
        except Halt as exc:
            reason = str(exc)
        except TimeoutError:
            reason = "deadline"
        except Exception:
            reason = "technical"
        finally:
            self.meter.close()
        return self.report(reason)


async def compare(a, b, **options):
    return await Run(a, b, **options).execute()


async def baseline(a, *, out, **options):
    if not Path(out).parent.is_dir():
        raise ValueError("missing target directory")
    run = Run(a, None, **options)
    started = int(time.time())
    report = await run.execute()
    if report["reason"] == "saved":
        content = dict(
            version=2,
            suite_digest=run.suite.digest,
            seed=run.seed,
            started=started,
            finished=int(time.time()),
            origin=report["evidence_source"],
            observations=[r and r.model_dump() for r in run.ref],
            original_nano_usd=run.meter.known if not run.meter.unknown else None,
        )
        snapshot = Reference.model_validate({**content, "checksum": fingerprint(content)})
        write_reference(out, snapshot)
    return report


async def check(b, *, reference, max_age=None, **options):
    ref = read_reference(reference)
    run = Run(None, b, seed=ref.seed, **options)
    age = ref.validate_for(run.suite, run.offline)
    run.history = ref
    run.warnings.append(
        "Historical reference. Age in seconds: " + str(int(age)) + ". Reuse correlates checks."
    )
    if max_age is not None and age > max_age:
        return run.report("stale_baseline")
    return await run.execute()
