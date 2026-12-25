from importlib.resources import files
from random import Random

import pytest
import yaml

from reply_canary.probes import (
    FAMILIES,
    GENERATORS,
    Template,
    load_suite,
    render,
    schedule,
    score,
)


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
        if a.family != "system":
            assert score(a, a.answer) == (False, True)
            assert score(a, a.marker + "|?") == (True, False)
        else:
            assert score(a, a.marker + " ") == (False, None)


def test_strict_json():
    probe = render(
        Template(
            id="point",
            family="format",
            generator="point",
            system="Start with {marker}|",
            user="{a} {b}",
        ),
        0,
        Random(1),
    )[0]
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
        b"schema_version: 2",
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


def test_every_generator_accepts_its_own_answer():
    for name, (_, family, scorer, fields, sized) in GENERATORS.items():
        template = Template(
            id=name,
            family=family,
            generator=name,
            level=6 if sized else 0,
            system="Say {marker}",
            user=" ".join("{" + f + "}" for f in sorted(fields)) or "Hi",
        )
        a, b = render(template, 0, Random(5))
        assert score(a, a.expected)[0] and score(a, a.expected)[1] in (True, None)
        assert a.expected == b.expected and a.user != b.user
        if scorer != "exact_marker":
            assert score(a, a.marker + "|wrong") == (True, False)


def test_initials_accept_other_words_and_reject_wrong_ones():
    template = Template(
        id="acrostic",
        family="format",
        generator="acrostic",
        level=3,
        system="{marker}",
        user="{target}",
    )
    probe = render(template, 0, Random(1))[0]
    initials = [w[0] for w in probe.answer.split()]
    other = " ".join(c + "xyz" for c in initials)
    assert score(probe, f"{probe.marker}|{other}") == (True, True)
    for bad in (other + " more", other.upper(), other.replace(" ", "  "), "zzzz zzzz zzzz"):
        assert score(probe, f"{probe.marker}|{bad}") == (True, False)
