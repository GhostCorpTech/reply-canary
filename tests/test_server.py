import json
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from reply_canary.judge_api import app as judge
from reply_canary.lab.api import Settings, create_app
from reply_canary.transport import Fixture


@pytest.fixture
def config(tmp_path):
    return Settings(tmp_path / "demo.db", 80, 10**9, 10**9, "http://testserver", "offline")


def decode(resp):
    assert resp.status_code == 200, resp.text
    result = []
    for block in resp.text.split("\n\n"):
        if not block or block.startswith(":"):
            continue
        lines = block.splitlines()
        result.append(
            (lines[1].removeprefix("event: "), json.loads(lines[2].removeprefix("data: ")))
        )
    assert [row["seq"] for _, row in result] == list(range(1, len(result) + 1))
    return result


def headers(client):
    key = client.app.state.operator.store.create()
    return {
        "Authorization": "Bearer " + key,
        "Idempotency-Key": uuid4().hex,
        "Origin": "http://testserver",
    }


def test_blinded_flow_offline(config):
    with TestClient(create_app(config)) as c:
        h = headers(c)
        assert c.get("/api/access").status_code == 401
        assert c.get("/api/access", headers=h).json()["remaining"] == 10
        assert c.get("/api/health").json()["mode"] == "offline"
        assert (
            c.post(
                "/api/runs", headers={**h, "Origin": "https://other.invalid"}, json={}
            ).status_code
            == 403
        )
        assert (
            c.post("/api/runs", headers=h, json={"url": "https://other.invalid"}).status_code == 422
        )
        result = c.post("/api/runs", headers=h, json={"system": "drop", "percent": 100})
        stream = decode(result)
        kinds = [name for name, _ in stream]
        assert kinds[-3:] == ["decision", "revealed", "done"], stream[-2:]
        assert stream[-3][1]["verdict"] == "changed"
        assert stream[-2][1]["counts"]["modified"] == 12
        assert all("scenario" not in p for n, p in stream[:-2])
        assert c.post("/api/runs", headers=h, json={}).status_code == 409
        assert c.get("/api/access", headers=h).json()["remaining"] == 9


def test_prompt_is_ephemeral_and_escaped(config):
    with TestClient(create_app(config)) as c:
        h = headers(c)
        message = "<script>private-message-x</script>"
        res = c.post(
            "/api/runs", headers=h, json={"system": "append", "prompt": message, "percent": 100}
        )
        assert message not in res.text and message.encode() not in config.database.read_bytes()
        decoded = decode(res)
        assert decoded[-2][1]["counts"]["modified"] == decoded[-3][1]["calls"]["B"]
        bad = c.post(
            "/api/runs",
            headers={**h, "Idempotency-Key": uuid4().hex},
            json={"system": "append", "prompt": message * 50, "percent": 100},
        )
        assert bad.status_code == 422 and message not in bad.text


def test_provider_failure_refunds_only_run(config):
    with TestClient(create_app(config, provided=(Fixture("outage"), Fixture()))) as client:
        h = headers(client)
        reply = decode(client.post("/api/runs", headers=h, json={}))
        assert client.get("/api/access", headers=h).json()["remaining"] == 10
        assert client.app.state.operator.store.daily_amount() > 0
        assert not any(d.get("verdict") == "changed" for _, d in reply)


async def test_detector_rejects_truth_and_nested_url():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=judge), base_url="http://unit"
    ) as client:
        r = await client.post("/step", json={"pairs": []})
        assert r.status_code == 200 and len(r.json()["next"]) == 12
        for payload in (
            {"scenario": "swap_model", "pairs": []},
            {"pairs": [{"url": "never-log-this"}]},
        ):
            r = await client.post("/step", json=payload)
            assert r.status_code == 422 and "never-log-this" not in r.text
