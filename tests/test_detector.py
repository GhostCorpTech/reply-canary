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
    assert decide(path(10)[:12])["e"] == pytest.approx(71.71896228)
    p = path(11)[:12]
    result = decide(p)
    assert result["e"] == pytest.approx(137.05608615)
    assert result["first"] == ["combined"] and result["verdict"] == "changed"
    swapped = [Pair(slot=x.slot, family=x.family, a=x.b, b=x.a) for x in p]
    assert decide(swapped)["e"] == result["e"]
    assert decide(swapped)["signals"]["marker"]["up"] == 11
    with pytest.raises(ValueError):
        decide(path(11)[:24])


def test_null_and_order():
    assert step(Prefix(pairs=[]))["next"] == list(range(12))
    assert decide(path())["history"] == [1.0] * 5
    with pytest.raises(ValueError):
        decide(path()[:-1])
    with pytest.raises(ValueError):
        decide(path()[::-1])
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
    assert decide(pairs)["verdict"] == "changed"
    assert decide(pairs, "behavior")["e"] == 1
    assert decide(pairs, "behavior")["signals"]["tokens"]["observed"] == 0
