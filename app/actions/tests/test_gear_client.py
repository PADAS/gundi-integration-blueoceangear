import json

import httpx
import pytest

from app.actions.buoy import GearApiClient, GearApiError


def gear_item(set_id="7c9e6679-7425-40de-944b-e07fc1f90ae7"):
    return {"id": set_id, "status": "deployed", "manufacturer": "Blue Ocean Gear", "devices": []}


@pytest.mark.asyncio
class TestGearApiClient:
    async def test_get_gears_follows_pages_and_filters_by_state(self):
        calls = []

        def handler(request):
            calls.append(request.url)
            if "page=2" in str(request.url):
                return httpx.Response(200, json={"data": {"results": [gear_item()], "next": None}})
            return httpx.Response(
                200,
                json={"data": {"results": [gear_item()], "next": "https://er.test/api/v1.0/gear/?page=2"}},
            )

        async with GearApiClient("https://er.test", "t", transport=httpx.MockTransport(handler)) as client:
            gears = await client.get_gears(state="deployed")

        assert len(gears) == 2
        assert calls[0].params["state"] == "deployed"
        assert calls[0].params["page_size"] == "500"

    async def test_send_gear_posts_payload_with_token(self):
        seen = {}

        def handler(request):
            seen["auth"] = request.headers["Authorization"]
            seen["body"] = json.loads(request.content)
            seen["path"] = request.url.path
            return httpx.Response(201, json={"set_id": "x"})

        async with GearApiClient("er.test", "t", transport=httpx.MockTransport(handler)) as client:
            await client.send_gear({"a": 1})

        assert seen == {"auth": "Bearer t", "body": {"a": 1}, "path": "/api/v1.0/gear/"}

    async def test_send_gear_raises_with_status_on_rejection(self):
        handler = lambda request: httpx.Response(400, text="OlderGearsetRejectedError")
        async with GearApiClient("https://er.test", "t", transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(GearApiError) as exc:
                await client.send_gear({})

        assert exc.value.status_code == 400
        assert "OlderGearsetRejectedError" in exc.value.body

    async def test_send_gear_raises_without_status_on_network_error(self):
        def handler(request):
            raise httpx.ConnectError("refused", request=request)

        async with GearApiClient("https://er.test", "t", transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(GearApiError) as error:
                await client.send_gear({"set_id": "x"})

        assert error.value.status_code is None

    async def test_send_gear_raises_on_redirect(self):
        def handler(request):
            return httpx.Response(301, headers={"Location": "https://er.test/api/v1.0/gear"})

        async with GearApiClient("https://er.test", "t", transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(GearApiError) as error:
                await client.send_gear({"set_id": "x"})

        assert error.value.status_code == 301
