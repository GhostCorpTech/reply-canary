"""Operator-only pilot and response pool collector with crash-safe per-slot receipts."""

import argparse
import asyncio
import json
import os
import random
import re
import time
from dataclasses import replace
from pathlib import Path
from statistics import median

import httpx

from reply_canary.billing import Halt, L, money
from reply_canary.lab.proxy import CASES, Scenario, transform
from reply_canary.probes import fingerprint, load_suite, schedule
from reply_canary.runner import observation
from reply_canary.transport import Draft, Endpoint, Fixture, Profile

ROOT = Path("eval/experiments")
ARMS = ("A", "none", *CASES)


def plan(phase, seed):
    suite = load_suite()
    rng = random.Random(seed)
    slots = schedule(suite, seed)
    if phase == "pilot":
        anchor = next(a for a, b in slots if a.family == "system" and a.user == b.user)
        for arm in ("G", "L"):
            for name in ("canary", "format"):
                probe = (
                    anchor
                    if name == "canary"
                    else next(a for a, b in slots if a.family == "format")
                )
                yield "preflight", probe, arm, name, Draft.original(probe)
        for slot in range(20):
            a, b = slots[slot]
            order = list(ARMS)
            rng.shuffle(order)
            for name in order:
                probe = a if name == "A" else b
                draft = (
                    Draft.original(probe)
                    if name == "A"
                    else transform(Scenario.named(name, 0 if name == "none" else 100), probe, True)[
                        0
                    ]
                )
                yield "dev", probe, "L" if name == "swap_model" else "G", name, draft
        for arm in ("G", "L"):
            for i in range(9):
                a, b = slots[i]
                if i < 3:
                    a = b = anchor
                elif i >= 6:
                    a, b = slots[
                        next(k for k in range(i, len(slots)) if slots[k][0].family == "accuracy")
                    ]
                for j, p in enumerate((a, b)):
                    d = Draft.original(p)
                    if i >= 6 and j:
                        d = replace(d, system="Give only the final integer.")
                    yield (
                        "diagnostic-" + str(i),
                        p,
                        arm,
                        ("repeat", "variation", "marker")[i // 3],
                        d,
                    )
    elif phase in ("dev", "holdout"):
        for a, b in slots:
            order = list(ARMS)
            rng.shuffle(order)
            for name in order:
                p = a if name == "A" else b
                draft = (
                    Draft.original(p)
                    if name == "A"
                    else transform(Scenario.named(name, 0 if name == "none" else 100), p, True)[0]
                )
                yield phase, p, "L" if name == "swap_model" else "G", name, draft
    else:
        raise ValueError("invalid phase")


def atomic(path, data):
    staging = path.with_suffix(".pending")
    with staging.open("w", encoding="utf-8") as f:
        json.dump(data, f, sort_keys=True, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    staging.replace(path)


def summary(rows):
    results = {}
    for model in ("G", "L"):
        subset = [r for r in rows if r["profile"] == model and r["state"] == "done"]
        if not subset:
            continue

        def distribution(field, group=subset):
            values = sorted(r[field] for r in group if r[field] is not None)
            if not values:
                return None
            return {"min": min(values), "median": median(values), "max": max(values)}

        results[model] = {
            "attempts": len(subset),
            "errors": sum(bool(r["error"]) for r in subset),
            "unknown": sum(r["cost"] is None for r in subset),
            "known_nano_usd": sum(r["cost"] or 0 for r in subset),
            "input": distribution("input"),
            "latency_ms": distribution("ms"),
            "marker_passes": sum(bool((r["observation"] or {}).get("marker")) for r in subset),
            "task_by_family": {
                family: [sum(vals), len(vals)]
                for family in ("format", "accuracy", "context")
                if (
                    vals := [
                        r["observation"]["task"]
                        for r in subset
                        if r["family"] == family and r["observation"]
                    ]
                )
            },
        }
    return results


async def collect(
    root,
    run_id,
    phase,
    seed,
    profiles,
    cap,
    live=False,
    allowance=180,
    through=None,
    accept_losses=False,
    parallel=1,
    fast_from=None,
):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", run_id):
        raise ValueError("invalid experiment ID")
    calls = list(plan(phase, seed))
    if (
        not 1 <= parallel <= 8
        or allowance != len(calls)
        or (through is not None and not 1 <= through <= allowance)
    ):
        raise ValueError("plan must match approval")
    if phase == "pilot" and (len(calls) != 180 or (live and cap > money("0.05"))):
        raise ValueError("pilot exceeds limits")
    if fast_from is not None and (phase != "pilot" or not live or not 0 <= fast_from < len(calls)):
        raise ValueError("format calibration is exclusive to the live pilot")
    root.mkdir(exist_ok=True, parents=True)
    folder = root / run_id
    folder.mkdir(exist_ok=True)
    ledger = root / "ledger.json"
    manifest = {
        "phase": phase,
        "id": run_id,
        "seed": seed,
        "suite": load_suite().digest,
        "mode": "live" if live else "synthetic",
        "cap": cap,
        "profiles": {
            k: {"tariff": vars(v.tariff), "model": v.profile.model if live else "synthetic"}
            for k, v in profiles.items()
        },
    }
    if any(ep.offline == live for ep in profiles.values()):
        raise ValueError("wrong source")
    meta = folder / "manifest.json"
    journal = folder / "meter.jsonl"
    # One operator at a time. Never reinterpret an interrupted dispatch as a cache miss.
    lock = root / "collector.lock"
    with lock.open("x") as guard:
        guard.write(run_id)
    try:
        if meta.exists():
            if json.loads(meta.read_bytes()) != manifest:
                raise Halt("manifest_mismatch")
        else:
            atomic(meta, manifest)
        if live:
            for endpoint in profiles.values():
                await endpoint.check_model()
        entries = json.loads(ledger.read_bytes()) if ledger.exists() else {}
        rows = {}
        if journal.exists():
            for line in journal.read_bytes().splitlines():
                row = json.loads(line)
                rows[row["call"]] = row

        def record(data):
            with journal.open("a", encoding="utf-8") as f:
                f.write(json.dumps(data, sort_keys=True) + "\n")
                f.flush()
                os.fsync(f.fileno())
            rows[data["call"]] = data

        async def submit(i, part, p, arm, kind, draft):
            ep = profiles[arm]
            fast = arm == "G" and fast_from is not None and i >= fast_from
            contract = [manifest, part, p.slot, kind, arm, i, vars(draft)]
            if fast:
                ep = Endpoint(ep.client, replace(ep.profile, disable_thinking=True))
                contract.append("thinking-disabled")
            key = fingerprint(contract)
            if i in rows:
                r = rows[i]
                if r["key"] != key or r["state"] != "done":
                    raise Halt("reconcile_before_resume")
                if r["error"] and (
                    not accept_losses
                    or r["error"]
                    not in (
                        "timeout",
                        "truncated",
                        "filtered",
                        "rejected",
                        "rate_limit",
                        "upstream",
                        "envelope",
                    )
                ):
                    raise Halt("check_failed_slot")
                if not r["error"] and r["usage"] is None:
                    raise Halt("missing_usage")
                if (r.get("upper_nano_usd") or 0) > r["reserve"]:
                    raise Halt("reconcile_usage")
                return
            held = sum(
                r["cost"] if r.get("cost") is not None else r.get("upper_nano_usd") or r["reserve"]
                for r in rows.values()
            )
            if held + ep.tariff.reserve > cap:
                raise Halt("budget")
            row = dict(
                call=i,
                key=key,
                part=part,
                slot=p.slot,
                kind=kind,
                profile=arm,
                family=p.family,
                disable_thinking=fast,
                state="dispatching",
                reserve=ep.tariff.reserve,
                time=int(time.time()),
            )
            record(row)
            answer = await ep.request(p, draft)
            u = answer.usage
            price = ep.tariff.bill(u)
            ceiling = ep.tariff.upper(u) if u else None
            obs = observation(p, answer) if not answer.error else None
            record(
                {
                    **row,
                    "state": "done",
                    "usage": u.model_dump() if u else None,
                    "input": u.prompt if u else None,
                    "ms": answer.ms,
                    "cost": price,
                    "upper_nano_usd": ceiling,
                    "error": answer.error,
                    "observation": obs.model_dump() if obs else None,
                    "same_text_digest": fingerprint(answer.text) if not answer.error else None,
                }
            )
            if (
                (
                    answer.error
                    and (
                        not accept_losses
                        or answer.error not in ("truncated", "filtered", "rejected")
                    )
                )
                or u is None
                or u.prompt > ep.tariff.input_bound
                or u.completion > ep.tariff.output_limit
            ):
                raise Halt(answer.error or "reconcile_usage")

        try:
            for start in range(0, len(calls[:through]), parallel):
                group = list(enumerate(calls[:through], start=0))[start : start + parallel]
                completed = await asyncio.gather(
                    *(submit(i, *args) for i, args in group), return_exceptions=True
                )
                for outcome in completed:
                    if isinstance(outcome, BaseException):
                        raise outcome
                # Count a metered truncation as a pilot observation about the generation limit.
                # Availability failures and repeated unusable responses trigger separate stops.
                errors = [r.get("error") for r in rows.values() if r.get("error")]
                if sum(e != "truncated" for e in errors) >= 5 or len(errors) >= 18:
                    raise Halt("too_many_failures")
        finally:
            spent = sum(r.get("cost") or 0 for r in rows.values())
            entries[run_id] = {
                "calls": len(rows),
                "held_or_known_nano_usd": sum(
                    r["cost"]
                    if r.get("cost") is not None
                    else r.get("upper_nano_usd") or r["reserve"]
                    for r in rows.values()
                ),
                "known_nano_usd": spent,
                "unknown": sum(r.get("cost") is None for r in rows.values()),
                "mode": manifest["mode"],
            }
            atomic(ledger, entries)
            atomic(folder / "diagnostics.json", summary(list(rows.values())))
        return entries[run_id]
    finally:
        lock.unlink(missing_ok=True)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=["pilot", "dev", "holdout"])
    parser.add_argument("run_id")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--live", action="store_true")
    parser.add_argument(
        "--accept-losses",
        action="store_true",
        help="Keep a prior completed error as a lost slot. Never reissue it.",
    )
    parser.add_argument("--timeout", type=int, default=20, choices=range(5, 121))
    parser.add_argument("--parallel", type=int, choices=range(1, 9), default=1)
    parser.add_argument("--budget-usd")
    parser.add_argument(
        "--fast-from",
        type=int,
        help="Request disabled thinking on G starting at this zero-based pilot slot",
    )
    parser.add_argument(
        "--through", type=int, help="Stop after this many planned slots, counting existing receipts"
    )
    args = parser.parse_args()
    size = 180 if args.phase == "pilot" else 420
    if args.live and not args.budget_usd:
        parser.error("Live collection requires an approved spending cap")
    async with httpx.AsyncClient(trust_env=False) as client:
        if args.live:
            people = {
                k: Endpoint(client, replace(Profile.env(k), timeout_s=args.timeout))
                for k in ("G", "L")
            }
        else:
            people = {"G": Fixture(), "L": Fixture()}
            people["L"].tariff = L
        try:
            print(
                json.dumps(
                    await collect(
                        ROOT,
                        args.run_id,
                        args.phase,
                        args.seed,
                        people,
                        money(args.budget_usd or "1"),
                        args.live,
                        size,
                        args.through,
                        args.accept_losses,
                        args.parallel,
                        args.fast_from,
                    )
                )
            )
        except (ValueError, OSError, Halt) as e:
            raise SystemExit(str(e) if isinstance(e, Halt) else "collection_failed") from None


if __name__ == "__main__":
    asyncio.run(main())
