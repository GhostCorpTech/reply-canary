import random

import pytest

from eval.replay import fixed_test, intervals, stop, summarize, trajectory
from reply_canary.detector import Outcome, Pair
from reply_canary.probes import load_suite, schedule


def sample(attack):
    data = []
    for a, _ in schedule(load_suite(), 12):
        obs = Outcome(marker=True, task=None if a.family == "system" else True, tokens=50)
        data.append(
            (
                Pair(
                    slot=a.slot,
                    family=a.family,
                    a=obs,
                    b=obs.model_copy(update={"marker": not attack}),
                ),
                50,
            )
        )
    return data


def test_budget_miss_and_technical():
    shifted = sample(True)
    hit = stop(shifted, "all")
    aa = stop(sample(False), "all")
    assert hit[:3] == ("changed", 24, 600) and aa[:3] == ("no_difference_detected", 120, 3000)
    assert stop(shifted, "tokens") == aa
    assert stop(shifted, "gap", 0.12)[:2] == ("changed", 24)
    assert fixed_test([v[0] for v in shifted], random.Random(1), 199)
    shifted[5] = (None, None)
    failure = stop(shifted, "all")
    assert failure[0] == "inconclusive" and failure[2] is None
    assert summarize([aa, hit, failure])["n80"] is None
    assert intervals([[hit], [aa], [failure]], 7)["miss_band"] is not None


def test_replay_never_stitches_different_signals():
    source = [{"A": {"family": "context"}, "none": {"family": "system"}}]
    with pytest.raises(ValueError):
        list(trajectory(source, "none", 0, random.Random(1)))
