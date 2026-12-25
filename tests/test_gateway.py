import json

import httpx
import pytest
from pydantic import SecretStr

from reply_canary.billing import LUNA, Tariff
from reply_canary.lab.gateway import create_gateway
from reply_canary.lab.proxy import CASES, FAULT_TEXT, Scenario
from reply_canary.probes import load_suite, schedule
from reply_canary.runner import compare
from reply_canary.transport import Draft, Endpoint, Fixture, Profile

CONTROL = Profile("http://upstream/v1", SecretStr("key-control"), "control-model", LUNA)
SWAP = Profile(
    "http://upstream/v1", SecretStr("key-swap"), "swap-model", Tariff(42, 210, 5, 8192, 1024)
)


class Upstream:
    """Records exactly what reaches the provider."""

    def __init__(self, status=200, headers=None):
        self.calls = []
        self.status, self.headers = status, headers

    def __call__(self, request):
        body = json.loads(request.content)
        self.calls.append((request.headers["authorization"], body))
        if self.status != 200:
            return httpx.Response(self.status, headers=self.headers, text="upstream-name")
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 1},
            },
        )


def wire(scenario, upstream, **options):
    app = create_gateway(scenario, CONTROL, SWAP, **options)
    # ASGITransport skips the lifespan, so attach the recording client directly.
    app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://proxy")
    profile = Profile("http://proxy/v1", SecretStr("local"), "control-model", LUNA)
    return app, Endpoint(client, profile)


@pytest.mark.parametrize("name", ["none", *CASES])
async def test_the_fault_really_reaches_the_provider(name):
    upstream = Upstream()
    app, endpoint = wire(Scenario.named(name, 0 if name == "none" else 100), upstream)
    probe = next(p for p, _ in schedule(load_suite(), 5) if p.family == "context")
    answer = await endpoint.request(probe, Draft.original(probe))
    assert answer.error is None and answer.text == "ok"
    key, body = upstream.calls[0]
    roles = {m["role"]: m["content"] for m in body["messages"]}
    assert (body["model"], key) == (
        ("swap-model", "Bearer key-swap")
        if name == "swap_model"
        else ("control-model", "Bearer key-control")
    )
    assert (probe.answer in roles["user"]) == (name != "truncate_context")
    assert roles.get("system") == {
        "drop_system": None,
        "replace_system": FAULT_TEXT,
        "append_system": f"{probe.system}\n\n{FAULT_TEXT}",
    }.get(name, probe.system)
    assert app.state.log == [
        {"selected": name != "none", "operations": [] if name == "none" else [name]}
    ]


async def test_replies_do_not_reveal_the_swap_or_the_upstream():
    app, endpoint = wire(Scenario.named("swap_model", 100), Upstream())
    body = {
        "model": "control-model",
        "messages": [{"role": "user", "content": "x"}],
        "max_tokens": 9,
    }
    reply = await endpoint.client.post("/v1/chat/completions", json=body)
    assert reply.json()["model"] == "control-model" and "swap" not in reply.text
    for status, kind, error in ((500, "text/plain", "upstream"), (403, "text/html", "gateway")):
        app, endpoint = wire(Scenario(), Upstream(status, {"content-type": kind}))
        probe = schedule(load_suite(), 5)[0][0]
        assert (await endpoint.request(probe, Draft.original(probe))).error == error
        reply = await endpoint.client.post("/v1/chat/completions", json=body)
        assert "upstream-name" not in reply.text


async def test_unsupported_requests_never_go_upstream():
    upstream = Upstream()
    _, endpoint = wire(Scenario(), upstream)
    for body in (
        {},
        {"model": "m", "messages": [], "max_tokens": 5},
        {
            "model": "m",
            "messages": [{"role": "user", "content": "x"}],
            "max_tokens": 5,
            "tools": [],
        },
    ):
        assert (await endpoint.client.post("/v1/chat/completions", json=body)).status_code == 422
    big = await endpoint.client.post("/v1/chat/completions", content=b"x" * 300_000)
    assert big.status_code == 413 and not upstream.calls


async def test_a_disabled_fault_goes_unnoticed_and_a_real_one_is_found():
    """Negative control: the verdict must follow the fault, not the presence of the proxy."""

    def answering(request):
        body = json.loads(request.content)
        roles = {m["role"]: m["content"] for m in body["messages"]}
        probe = next(p for p in probes if p.user == roles["user"])
        text = probe.expected if roles.get("system") == probe.system else probe.answer or "OAK"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 40 + len(probe.user) // 3, "completion_tokens": 1},
            },
        )

    probes = [p for pair in schedule(load_suite(), 77) for p in pair]
    for scenario, verdict in (
        (Scenario(), "no_difference_detected"),
        (Scenario.named("drop_system", 100), "changed"),
    ):
        _, endpoint = wire(scenario, answering)
        result = await compare(Fixture(), endpoint, budget_nano=10**9, seed=77)
        assert result["verdict"] == verdict
