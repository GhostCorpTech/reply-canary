import copy

import pytest

from eval import pool, replay, stats
from eval.panels import SEEDS, jobs, panel
from eval.report import live
from eval.tables import fill
from reply_canary.billing import Halt
from reply_canary.transport import Answer, Fixture


async def receipts(phase, folder, endpoints=None, cap=10**12):
    return await pool.run(folder, phase, {}, jobs(phase), endpoints or pool.fixtures(), cap)


async def test_replay_finds_faults_and_stays_quiet_without_them(tmp_path):
    rows = await receipts("dev", tmp_path)
    panels = replay.load(rows, SEEDS["dev"])
    cutoff = replay.fit(panels)
    found = replay.replay(panels, cutoff)
    assert found["drop_system/100"]["all"]["n80"] == 24
    assert found["drop_system/100"]["only-marker"]["detected_by"][0] == 1
    # The fixture answers the same for both models. A missed swap must be reported as missed.
    assert found["swap_model/100"]["all"]["detected_by"][-1] == 0
    quiet = replay.false_alarms(panels, cutoff)
    assert quiet["all"]["alarms"] == quiet["all"]["relabelled_alarms"] == 0


async def test_tampered_or_missing_receipts_are_rejected(tmp_path):
    rows = await receipts("dev", tmp_path)
    with pytest.raises(ValueError, match="missing"):
        replay.load(rows[:-1], SEEDS["dev"])
    with pytest.raises(ValueError, match="duplicate"):
        replay.load([*rows, rows[0]], SEEDS["dev"])
    with pytest.raises(ValueError, match="outside"):
        replay.load(rows, SEEDS["dev"][:1])
    edited = copy.deepcopy(rows)
    edited[3]["text"] = "something else"
    with pytest.raises(ValueError, match="stored score"):
        replay.load(edited, SEEDS["dev"])


def test_development_and_holdout_share_nothing():
    assert not set(SEEDS["dev"]) & set(SEEDS["holdout"])
    texts = {
        phase: {p.user for seed in SEEDS[phase] for _, _, _, p, _ in panel(seed)}
        - {"Reply with the single word OAK."}
        for phase in SEEDS
    }
    assert not texts["dev"] & texts["holdout"]


async def test_the_campaign_cap_holds_and_crashes_are_not_repeated(tmp_path):
    with pytest.raises(Halt, match="budget"):
        await receipts("dev", tmp_path / "poor", cap=5 * 10**6)
    spent = pool.update_ledger(tmp_path / "poor", "dev", [])
    assert spent <= 5 * 10**6

    class Crashing(Fixture):
        seen = 0

        async def request(self, probe, draft):
            self.seen += 1
            if self.seen == 40:
                raise RuntimeError("process died")
            return await super().request(probe, draft)

    broken = Crashing()
    with pytest.raises(ExceptionGroup):
        await receipts("dev", tmp_path / "crash", {pool.CONTROL: broken, pool.SWAP: Fixture()})
    rows = await receipts("dev", tmp_path / "crash")
    lost = [r for r in rows if r["error"] == "interrupted"]
    assert len(rows) == len(jobs("dev")) and 1 <= len(lost) <= sum(pool.PARALLEL.values())


async def test_firewall_refusals_are_asked_again_and_counted(tmp_path):
    class Firewalled(Fixture):
        refused = 0

        async def request(self, probe, draft):
            if self.refused < 3:
                self.refused += 1
                return Answer(error="gateway")
            return await super().request(probe, draft)

    both = {pool.CONTROL: Firewalled(), pool.SWAP: Fixture()}
    rows = await pool.run(tmp_path, "x", {}, jobs("dev")[:20], both, 10**12, pause=0)
    assert sum(r["refused"] for r in rows) == 3 and not any(r["error"] for r in rows)


def test_live_summary_refuses_dropped_checks():
    with pytest.raises(ValueError, match="dropped"):
        live([{"id": -1}])


def test_document_blocks():
    text = "a\n<!-- x -->\nold\n<!-- /x -->\nb"
    assert fill(text, {"x": "new"}) == "a\n<!-- x -->\nnew\n<!-- /x -->\nb"
    with pytest.raises(ValueError):
        fill(text, {})


def test_bands_do_not_claim_certainty_from_identical_panels():
    import numpy as np

    low, high = replay.band(np.ones((8, 5)), 1)
    assert low[-1] == pytest.approx(stats.exact_interval(8, 8)[0]) and high[-1] == 1
