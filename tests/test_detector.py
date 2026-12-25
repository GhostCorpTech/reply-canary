import math

import pytest
from pydantic import ValidationError

from reply_canary.detector import Outcome, Pair, Prefix, decide, e_value, step
from reply_canary.probes import load_suite, schedule


def path(k=0):
    return [
        Pair(
            slot=a.slot,
            family=a.family,
            a=Outcome(tokens=17, marker=True, task=None if a.family == "system" else True),
            b=Outcome(tokens=17, marker=a.slot >= k, task=None if a.family == "system" else True),
        )
        for a, b in schedule(load_suite(), 7)
    ]


def test_threshold_and_symmetric_directions():
    assert decide(path(9)[:12], 1)["e"] == pytest.approx((1.9**9 + 0.1**9) / 4 + 0.5)
    p = path(10)[:12]
    result = decide(p, 1)
    assert result["e"] == pytest.approx((1.9**10 + 0.1**10) / 4 + 0.5)
    assert result["first"] == ["marker"] and result["verdict"] == "changed"
    swapped = [Pair(slot=x.slot, family=x.family, a=x.b, b=x.a) for x in p]
    assert decide(swapped, 1)["e"] == result["e"]
    assert decide(swapped, 1)["signals"]["marker"]["up"] == 10
    with pytest.raises(ValueError):
        decide(path(11)[:24], 2)


def test_null_and_order():
    assert step(Prefix(pairs=[]))["next"] == list(range(12))
    assert decide(path(), 5)["history"] == [1.0] * 5
    with pytest.raises(ValueError):
        decide(path()[:-1], 4)
    with pytest.raises(ValueError):
        decide(path()[::-1], 5)
    with pytest.raises(ValidationError):
        Prefix.model_validate({"pairs": [], "scenario": "none"})


def test_nested_leaks():
    data = path()[0].model_dump()
    data["a"]["model"] = "secret"
    with pytest.raises(ValidationError):
        Pair.model_validate(data)


def test_each_bet_mixture_preserves_conditional_mean():
    for k in range(15):
        for j in range(15 - k):
            assert math.isclose(
                (e_value(k + 1, j) + e_value(k, j + 1)) / 2, e_value(k, j), rel_tol=1e-12
            )


def test_no_token_profile():
    pairs = [
        p.model_copy(update={"b": p.b.model_copy(update={"tokens": 300})}) for p in path()[:12]
    ]
    assert decide(pairs, 1)["verdict"] == "changed"
    assert decide(pairs, 1, "behavior")["e"] == 1
    assert decide(pairs, 1, "behavior")["signals"]["tokens"]["observed"] == 0


def test_lost_pairs_are_ties_until_too_many_are_gone():
    full = path()
    kept = [p for p in full if p.slot % 12 not in (2, 7)]
    assert decide(kept, 5)["verdict"] == "no_difference_detected"
    assert decide(kept, 5)["history"] == [1.0] * 5
    few = decide([p for p in full[:12] if p.slot < 7], 1)
    assert (few["verdict"], few["reason"]) == ("inconclusive", "coverage")
    no_context = decide([p for p in full[:12] if p.family != "context"], 1)
    assert no_context["verdict"] == "inconclusive"


def test_poor_coverage_outranks_an_alarm():
    batch = [p for p in path(12)[:12] if p.slot < 7]
    assert decide(batch, 1)["verdict"] == "inconclusive"
