"""Paid calls with receipts. One JSONL row per finished call, one hard cap for the campaign."""

import asyncio
import json
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from reply_canary.billing import LUNA, Halt, Tariff, Usage
from reply_canary.probes import Probe, score
from reply_canary.transport import AUTH_ERRORS, Answer, Draft, Endpoint, Fixture, Profile

ROOT = Path("eval/experiments")
CONTROL, SWAP, SIBLING = "gpt-6-luna", "gemini-3.1-flash-lite", "gpt-5.6-luna"
# Nanodollars per token, rounded up from the endpoint's price list.
TARIFFS = {
    CONTROL: LUNA,
    SWAP: Tariff(42, 210, 5, 8192, 1024),
    SIBLING: Tariff(24, 143, 3, 8192, 1024),
}
RETIRED = {"glm-5.3-flash": Tariff(39, 140, 11, 8192, 1024)}
PARALLEL = {CONTROL: 12, SWAP: 4, SIBLING: 6}
PAUSE_S = 5
REFUSALS = 60
WINDOW = 60


@dataclass(frozen=True)
class Job:
    id: str
    model: str
    probe: Probe
    draft: Draft
    meta: dict = field(default_factory=dict)


def charge(row, tariff: Tariff) -> int:
    """Upper bound for one receipt. Lost and abandoned attempts keep their whole reserve."""
    return tariff.ceiling(Usage(**row["usage"]) if row["usage"] else None, row.get("resent", 0))


def read_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def grade(probe: Probe, answer) -> dict:
    if answer.error:
        return {"marker": None, "task": None}
    marker, task = score(probe, answer.text)
    return {"marker": marker, "task": task}


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def update_ledger(root: Path, name: str, rows: list[dict]) -> int:
    """Record what this run cost at most and return the total for all runs."""
    path = root / "ledger.json"
    ledger = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    ledger[name] = {
        "calls": len(rows),
        "errors": sum(bool(r["error"]) for r in rows),
        "upper_nano_usd": sum(charge(r, (TARIFFS | RETIRED)[r["model"]]) for r in rows),
    }
    write_json(path, ledger)
    return sum(e["upper_nano_usd"] for e in ledger.values())


async def run(
    root: Path, name: str, manifest: dict, jobs: list[Job], endpoints, cap, pause=PAUSE_S
):
    """Resume by job ID. A call that was in flight during a crash is lost, never repeated."""
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    meta, receipts, inflight = (
        folder / f for f in ("manifest.json", "calls.jsonl", "inflight.log")
    )
    if meta.exists() and json.loads(meta.read_text(encoding="utf-8")) != manifest:
        raise Halt("manifest_mismatch")
    write_json(meta, manifest)
    receipts.touch()
    rows = read_rows(receipts)
    done = {r["id"] for r in rows}
    started = set(inflight.read_text().split()) if inflight.exists() else set()
    recent = deque(maxlen=WINDOW)
    total = update_ledger(root, name, rows)
    held = 0

    with receipts.open("a", encoding="utf-8") as out, inflight.open("a") as intents:

        def save(job, answer, refused=0):
            row = {
                "id": job.id,
                "model": job.model,
                **job.meta,
                "error": answer.error,
                "refused": refused,
                "resent": answer.resent,
                "text": answer.text[:400],
                **grade(job.probe, answer),
                "usage": answer.usage.model_dump() if answer.usage else None,
                "ms": answer.ms,
                "at": int(time.time()),
            }
            out.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
            out.flush()
            rows.append(row)
            return charge(row, TARIFFS[job.model])

        async def worker(queue):
            nonlocal total, held
            for job in queue:
                if job.id in done:
                    continue
                if job.id in started:
                    total += save(job, Answer(error="interrupted"))
                    continue
                reserve = endpoints[job.model].reserve
                if total + held + reserve > cap:
                    raise Halt("budget")
                if len(recent) == WINDOW and sum(recent) > WINDOW * 0.3:
                    raise Halt("unstable_provider")
                held += reserve
                intents.write(job.id + "\n")
                intents.flush()
                refused = 0
                while True:
                    answer = await endpoints[job.model].request(job.probe, job.draft)
                    if answer.error != "gateway":
                        break
                    # The firewall answered. The model never saw this request, so asking again
                    # is neither a second sample nor a second charge.
                    refused += 1
                    if refused > REFUSALS:
                        raise Halt("gateway")
                    await asyncio.sleep(pause)
                held -= reserve
                total += save(job, answer, refused)
                recent.append(bool(answer.error))
                if answer.error in AUTH_ERRORS:
                    raise Halt(answer.error)

        try:
            async with asyncio.TaskGroup() as group:
                for model, size in PARALLEL.items():
                    queue = iter([j for j in jobs if j.model == model])
                    for _ in range(size):
                        group.create_task(worker(queue))
        except* Halt as stop:
            raise Halt(str(stop.exceptions[0])) from None
        finally:
            update_ledger(root, name, rows)
    inflight.unlink()
    return rows


def live_endpoints(client: httpx.AsyncClient):
    """Address and key come from RC_CONTROL_*, RC_SWAP_* and RC_SIBLING_* only."""
    found = {}
    for alias, model in (("CONTROL", CONTROL), ("SWAP", SWAP), ("SIBLING", SIBLING)):
        profile = Profile.env(alias)
        if profile.model != model or profile.tariff != TARIFFS[model]:
            raise SystemExit(f"RC_{alias}_* does not match the published plan")
        found[model] = Endpoint(client, profile, asyncio.Semaphore(64))
    return found


def fixtures():
    return {model: Fixture() for model in TARIFFS}


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(trust_env=False, limits=httpx.Limits(max_connections=64))
