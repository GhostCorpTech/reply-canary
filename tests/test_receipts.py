import copy
import json

import pytest

from eval.pilot_report import PUBLIC, statistics


def test_confirmed_receipts_recompute_from_closed_calls():
    data = json.loads((PUBLIC / "pilot.json").read_bytes())
    summary = statistics(data)
    expected = json.loads((PUBLIC / "pilot-summary.json").read_bytes())
    assert summary == expected
    assert summary["held_or_known_nano_usd"] <= data["cap"] <= 50_000_000
    assert summary["attempted"] == summary["valid"] + sum(
        bool(row["error"]) for row in data["rows"]
    )
    assert sum(arm["attempts"] for arm in summary["profiles"].values()) == summary["attempted"]
    assert all(
        not set(row).intersection(("key", "base", "user", "system", "text", "headers", "url"))
        for row in data["rows"]
    )


def test_pilot_rejects_reuse_and_scoring_errors():
    data = json.loads((PUBLIC / "pilot.json").read_bytes())
    broken = copy.deepcopy(data)
    broken["rows"][3] = broken["rows"][2]
    with pytest.raises(ValueError):
        statistics(broken)
    ok = next(r for r in data["rows"] if r["observation"])
    bad = next(r for r in data["rows"] if r["error"])
    bad["observation"] = ok["observation"]
    with pytest.raises(ValueError):
        statistics(data)
