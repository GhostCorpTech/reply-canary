import json
from collections import Counter

import pytest

from eval.collect import collect, plan
from reply_canary.billing import Halt, money
from reply_canary.transport import Fixture


def test_volume_and_preflight():
    calls = list(plan("pilot", 51))
    assert Counter(row[2] for row in calls) == {"G": 140, "L": 40}
    assert [row[0] for row in calls[:4]] == ["preflight"] * 4
    assert len(list(plan("holdout", 99))) == 420


async def test_resume_and_prevent_overrun(tmp_path):
    profiles = {"G": Fixture(), "L": Fixture()}
    cap = money("0.05")
    receipt = await collect(tmp_path, "smoke", "pilot", 2, profiles, cap)
    assert receipt["calls"] == 180 and 0 < receipt["known_nano_usd"] < cap
    assert receipt == await collect(tmp_path, "smoke", "pilot", 2, profiles, cap)
    with pytest.raises(Halt):
        await collect(tmp_path, "smoke", "pilot", 3, profiles, cap)
    with pytest.raises(Halt):
        await collect(tmp_path, "too-small", "pilot", 1, profiles, 1)
    assert json.loads((tmp_path / "ledger.json").read_text())["too-small"]["calls"] == 0


async def test_interrupted_journal_does_not_repeat(tmp_path):
    class Interrupted(Fixture):
        async def request(self, p, d):
            raise OSError()

    with pytest.raises(OSError):
        await collect(tmp_path, "broken", "pilot", 1, dict(G=Interrupted(), L=Fixture()), 10**9)
    with pytest.raises(Halt, match="reconcile"):
        await collect(tmp_path, "broken", "pilot", 1, dict(G=Fixture(), L=Fixture()), 10**9)


async def test_register_timeout_and_resume_without_retry(tmp_path):
    from reply_canary.transport import Answer

    class Slow(Fixture):
        requests = 0

        async def request(self, p, draft):
            self.requests += 1
            if self.requests == 1:
                return Answer(error="timeout")
            return await super().request(p, draft)

    first = Slow()
    options = (tmp_path, "pilot", "pilot", 8, dict(G=first, L=Fixture()), money("0.048"))
    with pytest.raises(Halt, match="timeout"):
        await collect(*options, through=4)
    with pytest.raises(Halt, match="check_failed_slot"):
        await collect(*options, through=4)
    done = await collect(*options, through=4, accept_losses=True)
    assert first.requests == 2 and done["calls"] == 4 and done["unknown"] == 1
    assert done["held_or_known_nano_usd"] == done["known_nano_usd"] + first.tariff.reserve
