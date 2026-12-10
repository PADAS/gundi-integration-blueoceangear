from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.actions import handlers
from app.actions.blueoceangear import BuoyMessage, UpdatesPage
from app.actions.buoy import GearApiError
from app.actions.configurations import PullGearConfiguration


def recent_message(buoy_id):
    return BuoyMessage(
        buoy_id=buoy_id,
        time=datetime.now(tz=timezone.utc) - timedelta(minutes=30),
        position_latitude=42.0,
        position_longitude=-70.0,
    )


@pytest.fixture
def patched(mocker):
    auth = MagicMock(data={"username": "me@example.com", "password": "secret"})
    mocker.patch.object(handlers, "find_config_for_action", return_value=auth)
    state = mocker.patch.object(handlers, "state_manager")
    state.get_state = AsyncMock(return_value={"since_cursor": 5})
    state.set_state = AsyncMock()

    bog = MagicMock()
    bog.__aenter__ = AsyncMock(return_value=bog)
    bog.__aexit__ = AsyncMock(return_value=False)
    bog.login = AsyncMock()
    bog.get_updates = AsyncMock(
        side_effect=[
            UpdatesPage(messages=[recent_message("1803"), recent_message("1804")], since_cursor=9),
            UpdatesPage(messages=[], since_cursor=9),
        ]
    )
    mocker.patch.object(handlers, "BlueOceanGearClient", return_value=bog)

    gear = MagicMock()
    gear.__aenter__ = AsyncMock(return_value=gear)
    gear.__aexit__ = AsyncMock(return_value=False)
    gear.send_gear = AsyncMock()
    gear.get_gears = AsyncMock(return_value=[])
    mocker.patch.object(handlers, "GearApiClient", return_value=gear)
    activity = mocker.patch.object(handlers, "log_action_activity", new=AsyncMock())
    return MagicMock(state=state, bog=bog, gear=gear, activity=activity)


@pytest.mark.asyncio
class TestPullGear:
    async def run(self):
        integration = MagicMock(id="779ff3ab-5589-4f4c-9e0a-ae8d6c9edff0", configurations=[])
        config = PullGearConfiguration(er_token="token")
        return await handlers.action_pull_gear.__wrapped__.__wrapped__(integration, config)

    async def test_posts_each_buoy_and_saves_cursor_and_buoys(self, patched):
        result = await self.run()

        assert result == {"messages_read": 2, "gear_updates_sent": 2, "gear_updates_failed": 0}
        patched.bog.get_updates.assert_any_await(since=5)
        patched.bog.get_updates.assert_any_await(since=9)
        assert patched.state.set_state.await_args.args[2] == {"since_cursor": 9}
        assert patched.gear.send_gear.await_count == 2
        patched.gear.get_gears.assert_any_await(state="deployed")
        patched.gear.get_gears.assert_any_await(state="hauled")
        patched.activity.assert_not_awaited()

    async def test_refused_buoy_is_logged_and_the_rest_are_sent(self, patched):
        patched.gear.send_gear.side_effect = [GearApiError("bad", 400, "OlderGearsetRejectedError"), None]

        result = await self.run()

        assert result["gear_updates_failed"] == 1
        assert result["gear_updates_sent"] == 1
        patched.activity.assert_awaited_once()

    async def test_no_new_reports_reads_no_gear(self, patched):
        patched.bog.get_updates.side_effect = [UpdatesPage(messages=[], since_cursor=5)]

        result = await self.run()

        assert result == {"messages_read": 0, "gear_updates_sent": 0, "gear_updates_failed": 0}
        patched.gear.get_gears.assert_not_awaited()
