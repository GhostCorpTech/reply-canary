import numpy as np
import pytest

from eval.simulation import evidence, simulate, synth
from reply_canary.detector import e_value


def test_sequential_trace_matches_scalar_detector():
    x = synth(np.random.default_rng(42), 10, 0.3)
    path = evidence(x)
    for i, run in enumerate(x):
        for j in range(5):
            for k, signal in enumerate(run[: (j + 1) * 12].T):
                assert path[i, j, k] == pytest.approx(
                    e_value(int(sum(signal > 0)), int(sum(signal < 0)))
                )


def test_false_alarm_assumption_is_material():
    table = simulate(256)["results"]
    assert table["aa"]["mixture"]["detections"][-1] < 20
    assert table["asymmetric-cache-stress"]["mixture"]["detections"][-1] == 256
    assert table["drop-100"]["marker"]["n80"] == 24
