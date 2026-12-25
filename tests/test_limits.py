from reply_canary.billing import LUNA
from reply_canary.runner import Run
from reply_canary.transport import Fixture


async def test_budget_upper_is_not_actual_cost():
    run = Run(Fixture(), Fixture(), budget_nano=24 * LUNA.reserve, batches=1)
    result = await run.execute()
    assert result["cost"]["known_nano_usd"] < 24 * LUNA.reserve
    assert result["cost"]["held_nano_usd"] == 0
    assert result["calls"]["completed"] == 24
