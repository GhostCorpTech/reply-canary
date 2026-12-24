import asyncio
import json

import pytest

from eval.collect import collect
from reply_canary.billing import G, Halt
from reply_canary.transport import Fixture


async def test_parallel_slots_share_one_reserve(tmp_path):
    class Overlapping(Fixture):
        async def request(self, p, d):
            await asyncio.sleep(0)
            return await super().request(p, d)

    profiles = {"G": Overlapping(), "L": Overlapping()}
    ceiling = G.reserve * 2
    with pytest.raises(Halt, match="budget"):
        await collect(tmp_path, "cap", "pilot", 8, profiles, ceiling, parallel=6, through=12)
    rows = [
        json.loads(line) for line in (tmp_path / "cap" / "meter.jsonl").read_bytes().splitlines()
    ]
    assert len({r["call"] for r in rows}) == 2
    assert len(rows) == 4


async def test_partial_then_finish(tmp_path):
    args = tmp_path, "receipt", "pilot", 8, dict(G=Fixture(), L=Fixture()), 10**9
    await collect(*args, through=4)
    receipt = await collect(*args, through=24, parallel=8)
    assert receipt["calls"] == 24
    sent = [
        r["call"]
        for r in map(json.loads, (tmp_path / "receipt" / "meter.jsonl").read_bytes().splitlines())
        if r["state"] == "dispatching"
    ]
    assert sorted(sent) == list(range(24))
