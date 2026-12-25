import asyncio

import httpx
import pytest
from pydantic import SecretStr

from reply_canary.billing import LUNA, Halt, Meter, Usage, money
from reply_canary.probes import load_suite, schedule
from reply_canary.transport import Draft, Endpoint, Profile, parse


def test_money_and_partial_cache():
    assert money("0.01") == 10_000_000
    for s in ["-1", "nan", "0.00000000001", "inf", "0"]:
        with pytest.raises(ValueError):
            money(s)
    assert LUNA.bill(Usage(prompt=100, completion=2, cached=50)) == 832
    assert LUNA.bill(Usage(prompt=100, completion=2)) is None
    with pytest.raises(ValueError):
        Usage(prompt=1, completion=2, cached=2)


def test_reserve_and_settle():
    k = (1, "A")
    m = Meter(LUNA.reserve)
    with pytest.raises(Halt):
        m.reserve({k: LUNA.reserve, (1, "B"): LUNA.reserve})
    m.reserve({k: LUNA.reserve})
    m.start(k)
    with pytest.raises(Halt):
        m.start(k)
    m.finish(k, LUNA, None, 30)
    assert m.summary()["total_usd"] is None and m.held == LUNA.reserve
    m.close()
    assert m.unknown == 1
    with pytest.raises(Halt):
        m.reserve({(2, "A"): LUNA.reserve})


def test_missing_cache_keeps_upper_usage_without_inventing_a_price():
    m = Meter(LUNA.reserve)
    m.reserve({(1, "A"): LUNA.reserve})
    m.start((1, "A"))
    usage = Usage(prompt=78, completion=22)
    m.finish((1, "A"), LUNA, usage, 23)
    m.close()
    assert m.held == LUNA.upper(usage) and m.summary()["total_usd"] is None


def test_invalid_response_separate_from_provider_errors():
    assert parse({"choices": []}).error == "envelope"
    for reason in ["length", "content_filter"]:
        assert parse({"choices": [{"message": {"content": "yes"}, "finish_reason": reason}]}).error
    assert (
        parse({"choices": [{"message": {"content": "no"}, "finish_reason": "stop"}]}).usage is None
    )


async def test_real_chat_contract_over_loopback():
    calls = []

    async def handler(reader, writer):
        try:
            head = await reader.readuntil(b"\r\n\r\n")
            n = int(
                next(
                    line.split(b":")[1]
                    for line in head.lower().splitlines()
                    if line.startswith(b"content-length:")
                )
            )
            calls.append((head, await reader.readexactly(n)))
            writer.write(
                b"HTTP/1.1 401 Unauthorized\r\nContent-Length: 9\r\nConnection: close\r\n\r\nsensitive"
            )
            await writer.drain()
        finally:
            writer.close()

    server = await asyncio.start_server(handler, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    p = Profile(f"http://127.0.0.1:{port}/v1", SecretStr("private-value"), "profile", LUNA)
    assert "private-value" not in repr(p)
    async with server, httpx.AsyncClient(trust_env=False) as client:
        probe = schedule(load_suite(), 82)[0][0]
        resp = await Endpoint(client, p).request(probe, Draft.original(probe))
    assert len(calls) == 1 and b"POST /v1/chat/completions" in calls[0][0]
    assert b"private-value" in calls[0][0] and b"system" in calls[0][1]
    assert resp.error == "auth" and "sensitive" not in repr(resp)


async def test_hung_requests_are_resent_and_stay_on_the_bill():
    class Hanging(httpx.AsyncBaseTransport):
        def __init__(self, hang):
            self.left, self.calls = hang, 0

        async def handle_async_request(self, request):
            self.calls += 1
            if self.left:
                self.left -= 1
                await asyncio.sleep(5)
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "V7"}, "finish_reason": "stop"}],
                    "usage": {
                        "prompt_tokens": 37,
                        "completion_tokens": 2,
                        "prompt_tokens_details": {"cached_tokens": 0},
                    },
                },
            )

    probe = schedule(load_suite(), 82)[0][0]
    for hang, error, calls in ((0, None, 1), (2, None, 3), (9, "timeout", 3)):
        wire = Hanging(hang)
        profile = Profile("http://x/v1", SecretStr("k"), "m", LUNA, timeout_s=0.02, attempts=3)
        async with httpx.AsyncClient(transport=wire) as client:
            endpoint = Endpoint(client, profile)
            answer = await endpoint.request(probe, Draft.original(probe))
        assert (answer.error, wire.calls, answer.resent) == (error, calls, calls - 1)
        meter = Meter(endpoint.reserve)
        meter.reserve({(0, "A"): endpoint.reserve})
        meter.start((0, "A"))
        exact = meter.finish((0, "A"), LUNA, answer.usage, answer.ms, answer.resent)
        assert (exact is None) == (hang > 0) and meter.fault is None
        assert meter.held + meter.known == LUNA.ceiling(answer.usage, answer.resent)
