"""Replay checks from collected answers. Rescores every reply instead of trusting stored marks."""

import numpy as np

from reply_canary.detector import LIMIT, SIGNALS, Outcome, Pair, signs
from reply_canary.probes import FAMILIES, fingerprint, load_suite, schedule, score

from . import stats
from .panels import ARMS, panel

RATES = (10, 30, 100)
MASKS = 200
SWAPS = 500
BOOTSTRAP = 2000


def seed_for(*parts) -> int:
    return int(fingerprint(list(parts))[:15], 16)


def load(rows: list[dict], seeds) -> dict[int, list[dict]]:
    """Group receipts by panel and slot. Any gap, duplicate or altered score is an error."""
    found = {}
    for row in rows:
        key = (row["panel"], row["slot"], row["arm"])
        if key in found:
            raise ValueError(f"duplicate receipt {key}")
        found[key] = row
    panels = {}
    for seed in seeds:
        plan = schedule(load_suite(), seed)
        slots = [{} for _ in range(LIMIT)]
        for slot, arm, model, probe, _ in panel(seed):
            row = found.pop((seed, slot, arm), None)
            if row is None or row["model"] != model:
                raise ValueError(f"missing receipt {seed}/{slot}/{arm}")
            slots[slot][arm] = observe(probe, row)
        for slot, arms in enumerate(slots):
            arms.setdefault("truncate_context", arms["none"])
            arms["family"] = plan[slot][0].family
        panels[seed] = slots
    if found:
        raise ValueError("receipts outside the plan")
    return panels


def observe(probe, row) -> Outcome | None:
    if row["error"]:
        return None
    marker, task = score(probe, row["text"])
    if (marker, task) != (row["marker"], row["task"]):
        raise ValueError(f"stored score differs from the reply in {row['id']}")
    return Outcome(marker=marker, task=task, tokens=row["usage"]["prompt"])


def sign_rows(slots, arm):
    """Signs and validity of all sixty pairs for one arm against the control answer."""
    x = np.zeros((LIMIT, len(SIGNALS)), dtype=np.int8)
    valid = np.zeros(LIMIT, dtype=bool)
    for slot, arms in enumerate(slots):
        a, b = arms["A"], arms[arm]
        if a is None or b is None:
            continue
        valid[slot] = True
        for name, value in signs(Pair(slot=slot, family=arms["family"], a=a, b=b)).items():
            x[slot, SIGNALS.index(name)] = value
    return x, valid


def paths(slots, arm, rate, seed):
    """Partial replacement: each B request is altered independently with the given chance."""
    copies = 1 if rate == 100 else MASKS
    changed, changed_ok = sign_rows(slots, arm)
    plain, plain_ok = sign_rows(slots, "none")
    mask = np.random.default_rng(seed).random((copies, LIMIT)) * 100 < rate
    return np.where(mask[:, :, None], changed, plain), np.where(mask, changed_ok, plain_ok)


def families(slots, copies):
    row = np.array([FAMILIES.index(s["family"]) for s in slots])
    return np.broadcast_to(row, (copies, LIMIT))


def control_paths(slots, seed):
    """The observed no-change path first, then the same pairs with A and B swapped at random."""
    x, valid = sign_rows(slots, "none")
    swapped = stats.flips(x[None], np.random.default_rng(seed), SWAPS)
    return np.concatenate([x[None], swapped]), np.broadcast_to(valid, (SWAPS + 1, LIMIT))


def fit(dev) -> float:
    """Alert level of the simple gap rule, tuned for one percent on development panels."""
    return stats.fit_gap(
        np.concatenate([control_paths(s, seed_for("gap", p))[0] for p, s in dev.items()])
    )


def band(per_panel: np.ndarray, copies: int, seed: int):
    """Simultaneous 95% band over the five looks. Panels, not masks, are the independent unit."""
    n = len(per_panel)
    center = per_panel.mean(axis=0)
    rng = np.random.default_rng(seed)
    draws = per_panel[rng.integers(0, n, (BOOTSTRAP, n))].mean(axis=1)
    radius = np.sort(np.abs(draws - center).max(axis=1))[int(0.95 * BOOTSTRAP) - 1]
    low, high = np.maximum(0, center - radius), np.minimum(1, center + radius)
    # Identical panels carry no spread to resample, so use an exact bound instead: on panels when
    # each gave one path, on masks when each gave many and none of them behaved differently.
    trials = n if copies == 1 else copies
    floor, ceiling = stats.exact_interval(trials, trials)[0], stats.exact_interval(0, trials)[1]
    low = np.where(center == 1, np.minimum(low, floor), low)
    high = np.where(center == 0, np.maximum(high, ceiling), high)
    return low, high


def summarize(per_panel: list[np.ndarray], seed: int) -> dict:
    """Detection share by calls sent, averaged over masks within a panel, then over panels."""
    shares = np.array([np.array(stats.curve(s)) / len(s) for s in per_panel])
    mean = shares.mean(axis=0)
    low, high = band(shares, len(per_panel[0]), seed)
    return {
        "detected_by": [round(float(v), 4) for v in mean],
        "band": [[round(float(a), 4), round(float(b), 4)] for a, b in zip(low, high, strict=True)],
        "n80": stats.n80(mean),
        "n80_range": [stats.n80(high), stats.n80(low)],
        "inconclusive": round(
            float(np.mean([(s == stats.INCONCLUSIVE).mean() for s in per_panel])), 4
        ),
    }


def replay(panels, cutoff) -> dict:
    """Every scenario against every rule on the same paths."""
    results = {}
    for arm, rate in [(a, r) for a in ARMS[2:] for r in RATES]:
        found = {}
        for panel_seed, slots in panels.items():
            x, valid = paths(slots, arm, rate, seed_for(panel_seed, arm, rate))
            ok = stats.coverage(valid, families(slots, len(x)))
            rng = np.random.default_rng(seed_for("rules", panel_seed, arm, rate))
            for rule, hits in stats.rules(x, cutoff, rng).items():
                found.setdefault(rule, []).append(stats.stop(hits, ok))
        results[f"{arm}/{rate}"] = {
            rule: summarize(stops, seed_for("band", arm, rate, rule))
            for rule, stops in found.items()
        }
    return results


def false_alarms(panels, cutoff) -> dict:
    """Unmodified pairs only. Relabelled copies test the rule, not new endpoint behavior."""
    observed, relabelled = {}, {}
    for panel_seed, slots in panels.items():
        x, valid = control_paths(slots, seed_for("null", panel_seed))
        ok = stats.coverage(valid, families(slots, len(x)))
        rng = np.random.default_rng(seed_for("rules", panel_seed, "null"))
        for rule, hits in stats.rules(x, cutoff, rng).items():
            stops = stats.stop(hits, ok) > 0
            observed[rule] = observed.get(rule, 0) + int(stops[0])
            relabelled[rule] = relabelled.get(rule, 0) + int(stops[1:].sum())
    n = len(panels)
    return {
        rule: {
            "panels": n,
            "alarms": observed[rule],
            "relabelled": n * SWAPS,
            "relabelled_alarms": relabelled[rule],
        }
        for rule in observed
    }


def answers(rows) -> dict:
    """What the endpoint did in each arm, before any statistics."""
    cells = {}
    for arm in ARMS:
        group = [r for r in rows if r["arm"] == arm]
        good = [r for r in group if not r["error"]]
        cell = {"calls": len(group), "failed": len(group) - len(good)}
        cell["marker"] = [sum(r["marker"] for r in good), len(good)]
        for name in FAMILIES[1:]:
            tasks = [r["task"] for r in good if r["family"] == name]
            cell[name] = [sum(tasks), len(tasks)]
        cells[arm] = cell
    return cells
