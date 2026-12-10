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
    async def run(self, base_url="https://bog.test/api/v2"):
        integration = MagicMock(id="779ff3ab-5589-4f4c-9e0a-ae8d6c9edff0", configurations=[], base_url=base_url)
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
        assert patched.state.set_state.await_args.args[2] == {"since_cursor": 9}

    @pytest.mark.parametrize("status_code", [None, 301, 429, 503])
    async def test_keeps_the_old_cursor_when_a_send_can_work_later(self, patched, status_code):
        patched.gear.send_gear.side_effect = [GearApiError("down", status_code, "unavailable"), None]

        result = await self.run()

        assert result["gear_updates_failed"] == 1
        patched.state.set_state.assert_not_awaited()

    async def test_saves_the_cursor_from_an_empty_page(self, patched):
        patched.bog.get_updates.side_effect = [UpdatesPage(messages=[], since_cursor=12)]

        await self.run()

        assert patched.state.set_state.await_args.args[2] == {"since_cursor": 12}

    async def test_reads_blue_ocean_gear_at_the_route_base_url(self, patched):
        await self.run(base_url="https://bog.example/api/v2")

        handlers.BlueOceanGearClient.assert_called_with(base_url="https://bog.example/api/v2")

    async def test_uses_the_default_api_url_when_the_route_has_none(self, patched):
        await self.run(base_url=None)

        handlers.BlueOceanGearClient.assert_called_with(base_url=handlers.DEFAULT_BASE_URL)

    async def test_no_new_reports_reads_no_gear(self, patched):
        patched.bog.get_updates.side_effect = [UpdatesPage(messages=[], since_cursor=5)]

        result = await self.run()

        assert result == {"messages_read": 0, "gear_updates_sent": 0, "gear_updates_failed": 0}
        patched.gear.get_gears.assert_not_awaited()
