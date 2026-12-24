import random

import pytest

from eval.collect import plan
from eval.replay import panels, stop, trajectory
from eval.report import fit_gap, verify_panel
from reply_canary.billing import G
from reply_canary.probes import load_suite
from reply_canary.runner import observation
from reply_canary.transport import Fixture


async def test_end_to_end_panel_and_separation():
    group = {
        "suite": load_suite().digest,
        "purpose": "dev",
        "seed": 91,
        "profiles": {arm: {"tariff": vars(G)} for arm in ("G", "L")},
        "rows": [],
    }
    ep = Fixture()
    for i, (tag, p, arm, name, d) in enumerate(plan("dev", 91)):
        result = await ep.request(p, d)
        group["rows"].append(
            dict(
                call=i,
                part=tag,
                slot=p.slot,
                kind=name,
                profile=arm,
                family=p.family,
                observation=observation(p, result).model_dump(),
                error=result.error,
                usage=result.usage.model_dump(),
                cost=G.bill(result.usage),
            )
        )
    pool = panels([verify_panel(group)], "dev")
    assert fit_gap(pool) == 0
    assert (
        stop(list(trajectory(pool[0], "drop_system", 100, random.Random(1))), "all")[0] == "changed"
    )
    for missing in [[group, group], [{**group, "purpose": "holdout"}]]:
        with pytest.raises(ValueError):
            panels(missing, "dev")
    group["rows"][3]["cost"] = 0
    with pytest.raises(ValueError, match="cost"):
        verify_panel(group)
