import numpy as np
import pytest

from eval import stats
from eval.simulation import FAMILY, simulate, synth
from eval.stats import evidence
from reply_canary.detector import Outcome, Pair, decide, e_value
from reply_canary.probes import FAMILIES


def pair_from(slot, signs):
    """Any pair of outcomes with the requested signs. The detector only looks at signs."""
    family = FAMILIES[FAMILY[slot]]
    tokens, marker, *tasks, joint = (int(v) for v in signs)
    task = 0 if family == "system" else tasks[FAMILIES.index(family) - 1]
    for am in (False, True):
        for at in (False, True):
            bm, bt = am + marker, at + task
            if bm in (0, 1) and bt in (0, 1):
                a, b = (
                    Outcome(
                        marker=bool(m), task=None if family == "system" else bool(t), tokens=50 + n
                    )
                    for m, t, n in ((am, at, 0), (bm, bt, tokens))
                )
                if b.success - a.success == joint:
                    return Pair(slot=slot, family=family, a=a, b=b)
    raise AssertionError("impossible signs")


def test_sequential_trace_matches_scalar_detector():
    x = synth(np.random.default_rng(42), 10, 0.3)[0]
    path = evidence(x)
    for i, run in enumerate(x):
        for j in range(5):
            for k, signal in enumerate(run[: (j + 1) * 12].T):
                assert path[i, j, k] == pytest.approx(
                    e_value(int(sum(signal > 0)), int(sum(signal < 0)))
                )


def test_vectorized_rules_agree_with_the_shipped_detector():
    """The replay and the live service must stop at the same call for the same pairs."""
    rng = np.random.default_rng(7)
    x, valid = synth(rng, 60, 0.5, loss=0.05)
    family = np.broadcast_to(FAMILY, valid.shape)
    fast = stats.stop(stats.rules(x, 1, rng)["all"], stats.coverage(valid, family))
    for signs, ok, expected in zip(x, valid, fast, strict=True):
        pairs = [pair_from(slot, signs[slot]) for slot in range(60) if ok[slot]]
        for closed in range(1, 6):
            out = decide([p for p in pairs if p.slot < closed * 12], closed)
            if out["verdict"]:
                break
        outcome = {"changed": closed * 24, "no_difference_detected": 0, "inconclusive": -1}
        assert outcome[out["verdict"]] == expected


def test_guards_matter():
    """Each protection, once removed, must visibly fail."""
    table = simulate(1000)["results"]
    share = {s: {r: v["detected_by"][-1] / 1000 for r, v in t.items()} for s, t in table.items()}
    assert share["control"]["all"] <= 0.01
    assert share["control"]["peeking"] > 0.05  # No multiplicity control.
    assert share["broken-symmetry"]["all"] > 0.3  # No concurrent, randomly routed control.
    assert share["drop-100"]["only-marker"] == 1 and share["drop-100"]["only-tokens"] < 0.02


def test_exact_bounds():
    assert stats.exact_upper(0, 299) == pytest.approx(0.00997, abs=1e-4)
    assert stats.exact_interval(0, 10)[0] == 0
    assert stats.exact_interval(10, 10)[0] == pytest.approx(0.6915, abs=1e-3)
    table = stats.binomial_table(0.05)
    assert table[5] == 6 and table[6] == 6 and table[20] == 15
