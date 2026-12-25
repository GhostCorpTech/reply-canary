import pytest
from pydantic import ValidationError

from reply_canary.lab.proxy import CASES, Proxy, Scenario, clip, transform
from reply_canary.probes import load_suite, schedule
from reply_canary.runner import Run
from reply_canary.transport import Draft, Fixture


@pytest.mark.parametrize(
    "data",
    [
        dict(system="replace", prompt="a" * 501, percent=100),
        dict(system="keep", prompt="test"),
        dict(percent=30),
        dict(system="append", percent=30, prompt=" "),
        dict(system="append", percent=30, prompt="a\x00b"),
        dict(swap_model=True, percent=0),
        dict(percent=100, truncate_context=True, url="forbidden"),
        dict(percent=True, swap_model=True),
    ],
)
def test_bad_input(data):
    with pytest.raises(ValidationError):
        Scenario.model_validate(data)


def test_each_fault_touches_only_what_it_claims():
    for _, p in schedule(load_suite(), 33):
        original = Draft.original(p)
        for name in CASES:
            request, ops = transform(Scenario.named(name, 100), original)
            if name == "truncate_context":
                assert bool(ops) == (p.family == "context")
                if ops:
                    assert p.answer not in request.user and request.user.endswith(p.user[-40:])
                    assert request.system == original.system
            elif name == "swap_model":
                assert ops and request == original
            else:
                assert request.user == original.user and request.system != original.system
                assert (request.system is None) == (name == "drop_system")
                if name == "append_system":
                    assert request.system.startswith(original.system)
    assert transform(Scenario(), original) == (original, [])


def test_clip_keeps_short_messages_and_the_question():
    assert clip("short\nquestion") == "short\nquestion"
    text = "\n".join(["fact", *map(str, range(60)), "question"])
    assert clip(text).endswith("question") and "fact" not in clip(text)


async def test_blind_under_hidden_config_change():
    class Fixed(Fixture):
        async def request(self, p, d):
            return await super().request(p, Draft.original(p))

    async def trial(case):
        proxy = Proxy(case, seed=42)
        prefixes = []
        from reply_canary.detector import step

        async def judge(prefix):
            prefixes.append(prefix.model_dump_json())
            return step(prefix)

        run = Run(Fixed(), Fixed(), seed=13, budget_nano=10**9, route=proxy.route, judge=judge)
        verdict = await run.execute()
        return prefixes, verdict["stop"], proxy.reveal(set(range(60)), run.pairs)

    a = await trial(Scenario())
    b = await trial(Scenario(system="drop", percent=30))
    assert a[:2] == b[:2] and a[2] != b[2]
    assert b[2]["counts"]["modified"] > 0
