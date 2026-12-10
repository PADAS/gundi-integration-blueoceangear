import json

import httpx
import pytest

from app.actions.blueoceangear import BlueOceanGearAuthError, BlueOceanGearClient, BlueOceanGearError


def make_client(handler):
    return BlueOceanGearClient(base_url="https://bog.test/api/v2", transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
class TestBlueOceanGearClient:
    async def test_login_sends_credentials_and_stores_token(self):
        seen = {}

        def handler(request):
            seen["body"] = json.loads(request.content)
            seen["path"] = request.url.path
            return httpx.Response(200, json={"ok": True, "token": "abc"})

        async with make_client(handler) as client:
            await client.login("me@example.com", "secret")
            assert client.is_authenticated
        assert seen["path"] == "/api/v2/auth"
        assert seen["body"] == {"type": "login", "username": "me@example.com", "password": "secret"}

    async def test_login_raises_auth_error_when_refused(self):
        async with make_client(lambda r: httpx.Response(401, json={"ok": False})) as client:
            with pytest.raises(BlueOceanGearAuthError):
                await client.login("me@example.com", "wrong")

    async def test_login_raises_auth_error_when_no_token_returned(self):
        async with make_client(lambda r: httpx.Response(200, json={"ok": False})) as client:
            with pytest.raises(BlueOceanGearAuthError):
                await client.login("me@example.com", "wrong")

    @pytest.mark.parametrize("body", [b"null", b"[]", b'"token"'])
    async def test_login_raises_auth_error_when_response_is_not_an_object(self, body):
        async with make_client(lambda r: httpx.Response(200, content=body)) as client:
            with pytest.raises(BlueOceanGearAuthError):
                await client.login("me@example.com", "secret")

    async def test_get_updates_sends_bearer_token_and_cursor(self):
        seen = {}

        def handler(request):
            if request.url.path.endswith("/auth"):
                return httpx.Response(200, json={"ok": True, "token": "abc"})
            seen["auth"] = request.headers["Authorization"]
            seen["since"] = request.url.params.get("since")
            return httpx.Response(
                200,
                json={
                    "since_cursor": 42,
                    "messages": [
                        {
                            "buoy_id": 1803,
                            "time": "2026-12-01T10:00:00Z",
                            "position_latitude": 42.3,
                            "position_longitude": -70.3,
                            "water_temperature_mean": 9.5,
                        }
                    ],
                },
            )

        async with make_client(handler) as client:
            await client.login("u", "p")
            page = await client.get_updates(since=7)
        assert seen == {"auth": "Bearer abc", "since": "7"}
        assert page.since_cursor == 42
        assert page.messages[0].buoy_id == "1803"

    async def test_get_updates_leaves_out_since_on_first_read(self):
        seen = {}

        def handler(request):
            if request.url.path.endswith("/auth"):
                return httpx.Response(200, json={"ok": True, "token": "abc"})
            seen["params"] = dict(request.url.params)
            return httpx.Response(200, json={"messages": [], "since_cursor": 0})

        async with make_client(handler) as client:
            await client.login("u", "p")
            await client.get_updates()
        assert seen["params"] == {}

    async def test_get_updates_raises_auth_error_on_401(self):
        def handler(request):
            if request.url.path.endswith("/auth"):
                return httpx.Response(200, json={"ok": True, "token": "abc"})
            return httpx.Response(401)

        async with make_client(handler) as client:
            await client.login("u", "p")
            with pytest.raises(BlueOceanGearAuthError):
                await client.get_updates()
            assert not client.is_authenticated

    async def test_get_updates_raises_error_on_server_failure(self):
        def handler(request):
            if request.url.path.endswith("/auth"):
                return httpx.Response(200, json={"ok": True, "token": "abc"})
            return httpx.Response(503, text="down")

        async with make_client(handler) as client:
            await client.login("u", "p")
            with pytest.raises(BlueOceanGearError) as exc:
                await client.get_updates()
        assert exc.value.status_code == 503


class TestBuoyMessageTime:
    def test_reads_time_without_offset_as_utc(self):
        from datetime import datetime, timezone

        from app.actions.blueoceangear.types import BuoyMessage

        message = BuoyMessage(
            buoy_id=2372, time="2026-04-02 17:06:52", position_latitude=41.77, position_longitude=-70.50
        )

        assert message.time == datetime(2026, 4, 2, 17, 6, 52, tzinfo=timezone.utc)

    def test_converts_time_with_offset_to_utc(self):
        from datetime import datetime, timezone

        from app.actions.blueoceangear.types import BuoyMessage

        message = BuoyMessage(
            buoy_id=2372, time="2026-04-02T12:06:52-05:00", position_latitude=41.77, position_longitude=-70.50
        )

        assert message.time == datetime(2026, 4, 2, 17, 6, 52, tzinfo=timezone.utc)
        assert message.time.tzinfo == timezone.utc
