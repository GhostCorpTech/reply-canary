import asyncio
from types import SimpleNamespace

import pytest

from reply_canary.lab.access import Store
from reply_canary.lab.api import Operator
from reply_canary.lab.proxy import Scenario
from reply_canary.runner import local_step
from reply_canary.transport import Fixture


def new_run(tmp_path, ep, judge=local_step):
    store = Store(tmp_path / "lab.sqlite", 100, 10**9)
    owner = store.verify(store.create(), "loop")
    receipt = store.admit(owner, "one", 1)
    operator = Operator(
        SimpleNamespace(mode="offline", per_run=10**9, deadline=6), store, ep, ep, judge
    )
    return store, owner, receipt, operator


class Request:
    disconnected = False

    async def is_disconnected(self):
        return self.disconnected


async def test_user_closes_after_first_dispatch(tmp_path):
    class Waiting(Fixture):
        started = 0

        async def request(self, p, d):
            self.started += 1
            await asyncio.Event().wait()

    ep = Waiting()
    store, owner, ticket, op = new_run(tmp_path, ep)
    req = Request()
    flow = op.stream(req, owner, ticket, Scenario())
    assert "started" in await anext(flow)
    assert ep.started == 0
    assert "heartbeat" in await anext(flow)
    sent = ep.started
    assert 0 < sent <= 12
    req.disconnected = True
    with pytest.raises(StopAsyncIteration):
        await anext(flow)
    assert not op.active and store.access(owner)["remaining"] == 9
    await asyncio.sleep(0.03)
    assert ep.started == sent
    assert store.daily_amount() == sent * ep.tariff.reserve


async def test_gateway_failure_does_not_expose_truth(tmp_path):
    from reply_canary.billing import Halt

    async def unavailable(_):
        raise Halt("detector_unavailable")

    store, kid, receipt, operator = new_run(tmp_path, Fixture(), unavailable)
    chunks = [
        s
        async for s in operator.stream(
            Request(), kid, receipt, Scenario(system="drop", percent=100)
        )
    ]
    assert "event: failed" in "".join(chunks)
    assert "event: revealed" not in "".join(chunks)
    assert store.access(kid)["remaining"] == 10
    assert store.daily_amount() > 0
