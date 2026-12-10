"""Client for the Blue Ocean Gear buoy API (v2).

Plain arguments in, typed results or meaningful exceptions out. Retries and re-login belong to the caller.
"""

import logging
from typing import Optional

import httpx
import pydantic

from .types import UpdatesPage

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://buoy.blueoceangear.com/api/v2"


class BlueOceanGearError(Exception):
    """The Blue Ocean Gear API answered with an error or with something we can't read."""

    def __init__(self, message: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code


class BlueOceanGearAuthError(BlueOceanGearError):
    """The username or password was refused, or the token is no longer valid (HTTP 401)."""


class BlueOceanGearClient:
    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 30.0,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(base_url=self.base_url, timeout=timeout, transport=transport)
        self._token: Optional[str] = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self.close()

    async def close(self):
        await self._client.aclose()

    @property
    def is_authenticated(self) -> bool:
        return self._token is not None

    async def login(self, username: str, password: str) -> None:
        response = await self._client.post(
            "/auth", json={"type": "login", "username": username, "password": password}
        )
        if response.status_code in (401, 403):
            raise BlueOceanGearAuthError("Blue Ocean Gear refused the username or password.", response.status_code)
        self._raise_for_status(response)
        body = self._json(response)
        token = body.get("token") if isinstance(body, dict) else None
        if not isinstance(body, dict) or not body.get("ok") or not token:
            raise BlueOceanGearAuthError("Blue Ocean Gear sign-in didn't return a token.", response.status_code)
        self._token = token

    async def get_updates(self, since: Optional[int] = None) -> UpdatesPage:
        """Return one page (at most 1,000 messages) of updates after `since`. No `since` starts from the beginning."""
        if not self._token:
            raise BlueOceanGearAuthError("Call login() before get_updates().")
        params = {"since": since} if since is not None else None
        response = await self._client.get(
            "/updates", params=params, headers={"Authorization": f"Bearer {self._token}"}
        )
        if response.status_code == 401:
            self._token = None
            raise BlueOceanGearAuthError("Blue Ocean Gear token expired or was refused.", 401)
        self._raise_for_status(response)
        try:
            return UpdatesPage.parse_obj(self._json(response))
        except pydantic.ValidationError as e:
            raise BlueOceanGearError(f"Unexpected /updates response: {e}", response.status_code) from e

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        if response.is_error:
            raise BlueOceanGearError(
                f"Blue Ocean Gear API returned {response.status_code} for {response.request.url.path}: "
                f"{response.text[:500]}",
                response.status_code,
            )

    @staticmethod
    def _json(response: httpx.Response):
        try:
            return response.json()
        except ValueError as e:
            raise BlueOceanGearError(
                f"Blue Ocean Gear API returned non-JSON for {response.request.url.path}", response.status_code
            ) from e
