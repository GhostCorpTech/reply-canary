"""Replay complete panels by sampling paired rows, including missing pairs and misses."""

import math
import random
from collections import Counter, defaultdict
from statistics import median

from reply_canary.detector import BATCH, LIMIT, SIGNALS, Outcome, Pair, decide
from reply_canary.lab.proxy import CASES
from reply_canary.probes import fingerprint

RATES = (10, 30, 100)
LOOKS = tuple(range(24, 121, 24))


def panels(bundles, phase):
    histories = []
    seen = set()
    for data in bundles:
        if data["purpose"] != phase or data["seed"] in seen:
            raise ValueError("unapproved split or repeated panel")
        seen.add(data["seed"])
        groups = defaultdict(dict)
        for row in data["rows"]:
            k = row["kind"]
            group = groups[row["slot"]]
            if k in group or row["part"] != phase:
                raise ValueError("duplicate or contaminated pool")
            group[k] = row
        if sorted(groups) != list(range(LIMIT)) or any(
            set(g) != {"A", "none", *CASES} for g in groups.values()
        ):
            raise ValueError("incomplete panel")
        histories.append([groups[i] for i in range(LIMIT)])
    return histories


def trajectory(panel, name, pct, rng):
    for group in panel:
        a = group["A"]
        b = group[name if rng.randrange(100) < pct else "none"]
        if a["family"] != b["family"]:
            raise ValueError("broken pair")
        pair = None
        if a["observation"] and b["observation"]:
            pair = Pair(
                slot=a["slot"],
                family=a["family"],
                a=Outcome.model_validate(a["observation"]),
                b=Outcome.model_validate(b["observation"]),
            )
        cost = None if a["cost"] is None or b["cost"] is None else a["cost"] + b["cost"]
        yield pair, cost


def threshold(pairs):
    return abs(sum(pair.b.success - pair.a.success for pair in pairs)) / len(pairs)


def max_stat(rows):
    return max(
        abs(sum(s)) / math.sqrt(max(1, sum(abs(x) for x in s))) for s in zip(*rows, strict=True)
    )


def fixed_test(pairs, rng, permutations=999):
    # Flip a whole pair across all signals together to retain their dependence.
    rows = []
    for p in pairs:
        rows.append([int((v > 0) - (v < 0)) if v else 0 for v in p.differences().values()])
    observed = max_stat(rows)
    if observed == 0:
        return False
    ties = 0
    for _ in range(permutations):
        perm = [r if rng.getrandbits(1) else [-v for v in r] for r in rows]
        ties += max_stat(perm) >= observed
        if (1 + ties) * 100 > permutations + 1:
            return False
    return (ties + 1) * 100 <= permutations + 1


def stop(path, method, cutoff=None, seed=0):
    pairs = []
    spent = 0
    for offset in range(0, LIMIT, BATCH):
        closed = path[offset : offset + BATCH]
        if len(closed) != BATCH:
            raise ValueError("incomplete trajectory")
        for p, cost in closed:
            if cost is None:
                spent = None
            elif spent is not None:
                spent += cost
            if p is not None:
                pairs.append(p)
        calls = 2 * (offset + BATCH)
        if len(pairs) != calls // 2:
            return ("inconclusive", calls, spent, "incomplete_batch")
        first = "none"
        if method == "gap":
            if cutoff is None:
                raise ValueError("unfitted comparator")
            hit = threshold(pairs) > cutoff
            first = "joint"
        elif method == "permutation":
            hit = calls == 120 and fixed_test(pairs, random.Random(seed))
            first = "fixed"
        else:
            if method not in ("all", "behavior", *SIGNALS):
                raise ValueError("unknown method")
            out = decide(
                pairs,
                "behavior" if method == "behavior" else "all",
                (method,) if method in SIGNALS else SIGNALS,
            )
            hit = out["verdict"] == "changed"
            first = ",".join(out["first"])
        if hit:
            return ("changed", calls, spent, first)
    return ("no_difference_detected", 120, spent, "none")


def summarize(results):
    if not results:
        raise ValueError("no trials")
    hits = [q for outcome, q, _, _ in results if outcome == "changed"]
    curve = [sum(q <= look for q in hits) for look in LOOKS]
    return {
        "runs": len(results),
        "outcomes": dict(Counter(row[0] for row in results)),
        "calls_median": median(row[1] for row in results),
        "detected_by_calls": curve,
        "non_detections": len(results) - len(hits),
        "first": dict(Counter(row[3] for row in results if row[0] == "changed")),
        "n80": next(
            (k for k, total in zip(LOOKS, curve, strict=True) if total * 5 >= 4 * len(results)),
            None,
        ),
        "known_prices_nano_usd": [r[2] for r in results if r[2] is not None],
        "unknown_prices": sum(r[2] is None for r in results),
    }


def resample(
    blocks, seed, repeats, cutoff, methods=("all", "behavior", "gap", "permutation", *SIGNALS)
):
    out = {}
    for name, pct in [("none", 0), *((n, p) for n in CASES for p in RATES)]:
        rng = random.Random(fingerprint([seed, name, pct]))
        per_method = {m: [] for m in methods}
        for panel in blocks:
            per_block = defaultdict(list)
            for _ in range(repeats if pct in (10, 30) else 1):
                path = list(trajectory(panel, name, pct, rng))
                sub_seed = rng.getrandbits(63)
                for method in methods:
                    per_block[method].append(stop(path, method, cutoff, sub_seed))
            for method in methods:
                per_method[method].append(per_block[method])
        out[f"{name}/{pct}"] = {k: intervals(group, seed) for k, group in per_method.items()}
    return out


def intervals(blocks, seed):
    """Approximate simultaneous bands on five looks from independent whole panels."""
    stats = summarize([r for b in blocks for r in b])
    ranges = [summarize(b) for b in blocks]
    if len(blocks) < 2 or len({len(b) for b in blocks}) != 1:
        raise ValueError("equal-size independent panels required")
    center = [h / stats["runs"] for h in stats["detected_by_calls"]]
    rng = random.Random(seed)
    deviations = []
    for _ in range(2000):
        chosen = rng.choices(ranges, k=len(ranges))
        deviations.append(
            max(
                abs(sum(b["detected_by_calls"][i] for b in chosen) / stats["runs"] - d)
                for i, d in enumerate(center)
            )
        )
    radius = sorted(deviations)[1899]
    stats["panels"] = len(blocks)
    stats["band"] = (
        None if radius == 0 else [[max(0, d - radius), min(1, d + radius)] for d in center]
    )
    stats["n80_band"] = (
        None
        if not stats["band"]
        else [
            next(
                (n for n, interval in zip(LOOKS, stats["band"], strict=True) if interval[i] >= 0.8),
                None,
            )
            for i in (1, 0)
        ]
    )
    stats["miss_band"] = (
        None if not stats["band"] else [1 - stats["band"][-1][1], 1 - stats["band"][-1][0]]
    )
    costs = stats.pop("known_prices_nano_usd")
    stats["median_known_nano_usd"] = median(costs) if costs else None
    return stats
