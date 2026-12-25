"""Recompute the abandoned first pilot from its receipts. It guided the redesign, nothing else."""

import json
from collections import Counter, defaultdict
from statistics import median

from reply_canary.billing import Tariff, Usage
from reply_canary.probes import fingerprint

from .pool import ROOT

FOLDER = ROOT / "pilot"


def dist(values):
    seq = sorted(values)
    if not seq:
        return None
    return [seq[0], median(seq), seq[-1]]


def statistics(data):
    if data["purpose"] != "development":
        raise ValueError("incompatible pilot")
    rows = data["rows"]
    if [r["call"] for r in rows] != list(range(len(rows))):
        raise ValueError("modified or reordered receipt")
    held = known = upper = missing = 0
    for r in rows:
        arm = r["profile"]
        if bool(r["error"]) == bool(r["observation"]):
            raise ValueError("failure counted as a behavioral signal")
        if r["observation"] and r["observation"]["tokens"] != r["usage"]["prompt"]:
            raise ValueError("invalid scored observation")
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


def main(check=False):
    data = json.loads((FOLDER / "calls.json").read_text(encoding="utf-8"))
    summary = FOLDER / "summary.json"
    fresh = statistics(data)
    if check:
        if json.loads(summary.read_text(encoding="utf-8")) != fresh:
            raise SystemExit("Pilot summary differs from its receipts")
    else:
        summary.write_text(json.dumps(fresh, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
