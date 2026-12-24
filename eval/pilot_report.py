"""Promote only closed, text-free measurements. Recompute pilot diagnostics without credentials."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from reply_canary.billing import Tariff, Usage
from reply_canary.detector import Outcome
from reply_canary.probes import fingerprint, unique_object

from .collect import plan

PUBLIC = Path("eval/evidence")
FIELDS = (
    "call",
    "slot",
    "part",
    "profile",
    "family",
    "kind",
    "ms",
    "usage",
    "error",
    "observation",
    "same_text_digest",
    "disable_thinking",
)
SAFE_ERRORS = {
    None,
    "timeout",
    "upstream",
    "rejected",
    "technical",
    "rate_limit",
    "envelope",
    "transport",
    "truncated",
    "filtered",
    "auth",
    "balance",
}


def export(folder: Path):
    meta = json.loads((folder / "manifest.json").read_bytes(), object_pairs_hook=unique_object)
    if meta["mode"] != "live" or meta["phase"] != "pilot":
        raise ValueError("review requires a live pilot")
    latest = {}
    for line in (folder / "meter.jsonl").read_bytes().splitlines():
        row = json.loads(line, object_pairs_hook=unique_object)
        if (row["call"] in latest) != (row["state"] == "done"):
            raise ValueError("unexpected transition")
        latest[row["call"]] = row
    if any(r["state"] != "done" for r in latest.values()):
        raise ValueError("reconcile unclosed calls")
    clean = [
        {k: latest[i].get(k, False) if k == "disable_thinking" else latest[i][k] for k in FIELDS}
        for i in range(len(latest))
    ]
    return {
        "schema": 1,
        "purpose": "development",
        "route": "third-party OpenAI-compatible endpoint",
        "seed": meta["seed"],
        "suite": meta["suite"],
        "cap": meta["cap"],
        "profiles": {
            arm: dict(model=p["model"], tariff=p["tariff"]) for arm, p in meta["profiles"].items()
        },
        "rows": clean,
    }


def dist(values):
    seq = sorted(values)
    if not seq:
        return None
    return [seq[0], median(seq), seq[-1]]


def statistics(data):
    from reply_canary.probes import load_suite

    if data["suite"] != load_suite().digest or data["purpose"] != "development":
        raise ValueError("incompatible pilot")
    slots = list(plan("pilot", data["seed"]))
    rows = data["rows"]
    if not 0 < len(rows) <= len(slots):
        raise ValueError("invalid pilot size")
    held = known = upper = missing = 0
    for i, r in enumerate(rows):
        part, p, arm, kind, _ = slots[i]
        if set(r) != set(FIELDS) or [r[k] for k in FIELDS[:6]] != [
            i,
            p.slot,
            part,
            arm,
            p.family,
            kind,
        ]:
            raise ValueError("modified or reordered receipt")
        if r["error"] not in SAFE_ERRORS or type(r["ms"]) is not int or r["ms"] < 0:
            raise ValueError("unexpected diagnostic")
        if not r["error"]:
            obs = Outcome.model_validate(r["observation"])
            if (obs.task is None) != (p.family == "system") or obs.tokens != r["usage"]["prompt"]:
                raise ValueError("invalid scored observation")
        elif r["observation"] is not None:
            raise ValueError("failure counted as a behavioral signal")
        price = Tariff(**data["profiles"][arm]["tariff"])
        use = Usage.model_validate(r["usage"]) if r["usage"] else None
        bill = price.bill(use)
        if use is None:
            held += price.reserve
        else:
            upper += bill if bill is not None else price.upper(use)
        if bill is not None:
            known += bill
        else:
            missing += 1
    if upper + held > data["cap"]:
        raise ValueError("operator ceiling exceeded")
    by_model = {}
    for arm in ("G", "L"):
        subset = [r for r in rows if r["profile"] == arm]
        valid = [r for r in subset if r["observation"]]
        base = [
            r
            for r in valid
            if r["kind"] in ("A", "none", "canary", "format", "repeat", "variation")
        ]
        family = {}
        for f in ("system", "format", "accuracy", "context"):
            obs = [r["observation"] for r in base if r["family"] == f]
            if obs:
                family[f] = {
                    "n": len(obs),
                    "marker": sum(o["marker"] for o in obs),
                    "task": sum(o["task"] is True for o in obs) if f != "system" else None,
                }
        by_model[arm] = {
            "model": data["profiles"][arm]["model"],
            "attempts": len(subset),
            "valid": len(valid),
            "errors": dict(Counter(r["error"] for r in subset if r["error"])),
            "latency_ms_min_median_max": dist(r["ms"] for r in valid),
            "input_min_median_max": dist(r["usage"]["prompt"] for r in subset if r["usage"]),
            "output_min_median_max": dist(r["usage"]["completion"] for r in subset if r["usage"]),
            "missing_cache": sum(
                r["usage"] is not None and r["usage"]["cached"] is None for r in subset
            ),
            "control_probes": family,
            "thinking_request": {
                name: {
                    "attempts": len(block),
                    "valid": sum(r["observation"] is not None for r in block),
                    "truncated": sum(r["error"] == "truncated" for r in block),
                    "ms": dist(r["ms"] for r in block if r["observation"]),
                }
                for flag, name in [(False, "default"), (True, "requested_off")]
                if (block := [r for r in subset if r["disable_thinking"] is flag])
            },
        }
    per_variant = defaultdict(list)
    for r in rows:
        if r["part"] == "dev":
            per_variant[r["slot"]].append(r)
    cells = {}
    for name in sorted({r["kind"] for group in per_variant.values() for r in group} - {"A"}):
        pairs = []
        for group in per_variant.values():
            by = {r["kind"]: r for r in group}
            if name in by and "A" in by:
                pairs.append((by["A"], by[name]))
        closed = [(a, b) for a, b in pairs if a["observation"] and b["observation"]]
        cells[name] = {
            "paired": len(pairs),
            "full_profile_match": sum(
                a["disable_thinking"] == b["disable_thinking"] for a, b in closed
            ),
            "valid": len(closed),
            "marker_lost": sum(
                a["observation"]["marker"] and not b["observation"]["marker"] for a, b in closed
            ),
            "marker_gained": sum(
                b["observation"]["marker"] and not a["observation"]["marker"] for a, b in closed
            ),
            "input_delta_min_median_max": dist(
                b["prompt"] - a["prompt"] for a, b in [(x["usage"], y["usage"]) for x, y in closed]
            ),
        }
    return {
        "source_checksum": fingerprint(data),
        "attempted": len(rows),
        "valid": sum(bool(r["observation"]) for r in rows),
        "known_nano_usd": known,
        "unpriced_calls": missing,
        "with_usage_upper_nano_usd": upper,
        "unmetered_reserve_nano_usd": held,
        "held_or_known_nano_usd": held + upper,
        "profiles": by_model,
        "exploratory_pairs": cells,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check and args.export:
        parser.error("Choose either export or verification")
    evidence = PUBLIC / "pilot.json"
    report = PUBLIC / "pilot-summary.json"
    if args.export:
        source = export(args.export)
        statistics(source)
        PUBLIC.mkdir(exist_ok=True, parents=True)
        evidence.write_text(json.dumps(source, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    data = json.loads(evidence.read_bytes(), object_pairs_hook=unique_object)
    rendered = json.dumps(statistics(data), indent=2, sort_keys=True) + "\n"
    if args.check:
        if rendered != report.read_text(encoding="utf-8"):
            raise SystemExit("Pilot summary differs from receipts")
    else:
        report.write_text(rendered, encoding="utf-8")
        print(rendered)


if __name__ == "__main__":
    main()
