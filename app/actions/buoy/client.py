"""Minimal client for the EarthRanger Buoy gear endpoint (POST /api/v1.0/gear/)."""

from typing import Any, Dict, List, Optional

import httpx
import pydantic

from .types import BuoyGear


class GearApiError(Exception):
    def __init__(self, message: str, status_code: Optional[int] = None, body: str = ""):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


class GearApiClient:
    def __init__(
        self,
        er_site: str,
        er_token: str,
        timeout: float = 30.0,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        site = er_site.rstrip("/")
        if not site.startswith(("http://", "https://")):
            site = f"https://{site}"
        self._client = httpx.AsyncClient(
            base_url=site,
            timeout=timeout,
            transport=transport,
            headers={"Authorization": f"Bearer {er_token}", "Content-Type": "application/json"},
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self.close()

    async def close(self):
        await self._client.aclose()

    async def get_gears(self, state: str, page_size: int = 500) -> List[BuoyGear]:
        """Return every gear set in the given state ("deployed" or "hauled"), following the pages."""
        gears: List[BuoyGear] = []
        url: Optional[str] = "/api/v1.0/gear/"
        params: Optional[dict] = {"state": state, "page_size": page_size, "include_empty_location": "true"}
        while url:
            response = await self._client.get(url, params=params)
            if response.is_error:
                raise GearApiError(
                    f"Gear API returned {response.status_code}: {response.text[:500]}",
                    response.status_code,
                    response.text,
                )
            try:
                page = response.json()["data"]
                gears.extend(BuoyGear.parse_obj(item) for item in page["results"])
            except (ValueError, KeyError, TypeError, pydantic.ValidationError) as e:
                raise GearApiError(f"Unexpected gear list response: {e}", response.status_code) from e
            url = page.get("next")
            params = None  # the next link already carries the query
        return gears

    async def send_gear(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        response = await self._client.post("/api/v1.0/gear/", json=payload)
        if response.is_error:
            raise GearApiError(
                f"Gear API returned {response.status_code}: {response.text[:500]}",
                response.status_code,
                response.text,
            )
        try:
            return response.json()
        except ValueError:
            return {}
