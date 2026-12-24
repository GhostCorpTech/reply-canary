import asyncio
import json
import shutil
import subprocess
import sys

import pytest

from reply_canary.billing import G, Usage
from reply_canary.runner import Run, baseline, check, compare, read_reference
from reply_canary.transport import Answer, Fixture


async def test_offline_control_changed_and_budget():
    a = Fixture()
    same = await compare(a, a, budget_nano=10**9)
    assert same["verdict"] == "no_difference_detected" and same["calls"]["completed"] == 120
    hit = await compare(a, Fixture("system-drop"), budget_nano=10**9)
    assert hit["verdict"] == "changed" and hit["calls"]["A"] == 12
    empty = await compare(a, a, budget_nano=G.reserve * 24 - 1)
    assert empty["verdict"] == "inconclusive" and empty["calls"]["completed"] == 0
    limited = await compare(a, a, budget_nano=G.reserve * 25)
    assert limited["reason"] == "budget" and limited["calls"]["completed"] == 24
    assert (await compare(a, a, budget_nano=10**9, batches=1))["verdict"] == "inconclusive"


async def test_baseline_age_corruption_and_check(tmp_path):
    ref = tmp_path / "ref.json"
    await baseline(Fixture(), out=ref, budget_nano=10**9)
    original = read_reference(ref)
    assert len(original.observations) == 60
    assert "system" not in ref.read_text()
    report = await check(Fixture("system-drop"), reference=ref, budget_nano=10**9)
    assert report["verdict"] == "changed"
    assert report["calls"]["A"] == 0 and report["calls"]["from_reference"] == 12
    stale = await check(Fixture(), reference=ref, max_age=0, budget_nano=10**9)
    assert stale["reason"] == "stale_baseline" and stale["calls"]["B"] == 0
    ref.write_text(ref.read_text().replace('"marker": true', '"marker": false', 1))
    with pytest.raises(ValueError):
        await check(Fixture(), reference=ref, budget_nano=10**9)


async def test_unavailable_never_reports_change():
    bad = await compare(Fixture(), Fixture("outage"), budget_nano=10**9)
    assert bad["verdict"] == "inconclusive" and bad["cost"]["unknown_calls"] > 0
    assert bad["stop"]["history"] == [] and bad["cost"]["total_usd"] is None

    class Failing(Fixture):
        async def request(self, p, d):
            return Answer(usage=Usage(prompt=3, completion=1, cached=0), error="truncated")

    incomplete = await compare(Fixture(), Failing(), budget_nano=10**9)
    assert (
        incomplete["reason"] == "incomplete_batch"
        and incomplete["provider_errors"]["B"]["truncated"]
    )


async def test_cancel_closes_tasks():
    entered = asyncio.Event()

    class Block(Fixture):
        async def request(self, p, d):
            entered.set()
            await asyncio.Event().wait()

    run = Run(Block(), Block(), budget_nano=10**9)
    task = asyncio.create_task(run.execute())
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert run.meter.held == sum(run.meter.sent.values()) * G.reserve and not run.meter._open
    with pytest.raises(ValueError):
        await run.execute()


def test_cli_installed(tmp_path):
    cli = shutil.which("reply-canary") or str(
        __import__("pathlib").Path(sys.executable).with_name("reply-canary.exe")
    )

    def call(args, code):
        p = subprocess.run(
            [cli, *args, "--json"], capture_output=True, encoding="utf-8", timeout=10
        )
        assert p.returncode == code, p.stderr
        return json.loads(p.stdout)

    assert (
        call(["compare", "A", "B", "--fixture", "system-drop"], 1)["evidence_source"] == "offline"
    )
    ref = str(tmp_path / "valid.json")
    call(["baseline", "A", "--out", ref, "--fixture", "control"], 0)
    call(["check", "B", "--baseline", ref, "--fixture", "control"], 0)
    call(["compare", "A", "B", "--fixture", "outage"], 3)
    assert call(["compare", "unconfigured", "B", "--dry-run"], 2)["status"] == "failed"
