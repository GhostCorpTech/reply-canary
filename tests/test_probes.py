from importlib.resources import files

import pytest
import yaml

from reply_canary.probes import FAMILIES, load_suite, schedule, score


def test_matched_schedule_and_control():
    suite = load_suite()
    plan = schedule(suite, 44)
    assert len(plan) == 60 and plan == schedule(suite, 44) and plan != schedule(suite, 45)
    for start in range(0, 60, 12):
        batch = plan[start : start + 12]
        for family in FAMILIES:
            assert sum(a.family == family for a, b in batch) == 3
        assert sum(a.user == b.user for a, b in batch) == 1
    for index, (a, b) in enumerate(plan):
        assert a.expected == b.expected and a.slot == b.slot == index
        assert a.marker not in a.user
        assert score(a, a.expected) == (True, None if a.family == "system" else True)
        if a.tail:
            assert a.answer not in a.tail and a.user.endswith(a.tail)
        if a.family != "system":
            assert score(a, a.answer) == (False, True)
            assert score(a, a.marker + "|?") == (True, False)
        else:
            assert score(a, a.marker + " ") == (False, None)


def test_strict_json():
    probe = next(a for a, b in schedule(load_suite(), 1) if a.family == "format")
    for body in [
        probe.answer.replace("{", '{"point":0,'),
        probe.answer + " extra",
        probe.answer.replace("]", ".0]"),
        "[]",
    ]:
        assert score(probe, probe.marker + "|" + body) == (True, False)


@pytest.mark.parametrize(
    "bad",
    [
        b"unknown: true",
        b"schema_version: 1",
        b"url: !!str forbidden",
        b"a: &a [1, *a]",
        b"a: [[[[[[[[[[1]]]]]]]]]]",
        b"a: " + b"x" * 65536,
    ],
)
def test_bad_yaml(bad):
    raw = files("reply_canary").joinpath("suite.yaml").read_bytes()
    with pytest.raises((ValueError, yaml.YAMLError)):
        load_suite(raw + b"\n" + bad)
    with pytest.raises(ValueError):
        load_suite(raw.replace(b"{fact}", b"{fact.__class__}"))
