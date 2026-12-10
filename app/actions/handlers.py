import logging
from typing import Dict, List, Optional

from gundi_core.events import LogLevel
from gundi_core.schemas.v2 import Integration

from app.services.action_scheduler import crontab_schedule
from app.services.activity_logger import activity_logger, log_action_activity
from app.services.state import IntegrationStateManager
from app.services.utils import find_config_for_action

from .blueoceangear import BlueOceanGearAuthError, BlueOceanGearClient, BlueOceanGearError, BuoyMessage
from .blueoceangear.client import DEFAULT_BASE_URL
from .buoy import GearApiClient, GearApiError
from .configurations import AuthenticateConfig, PullGearConfiguration
from .gear_sync import build_payloads

logger = logging.getLogger(__name__)

state_manager = IntegrationStateManager()

PULL_ACTION_ID = "pull_gear"


def _api_url(integration: Integration) -> str:
    # The route's base URL, which the runner already checks for draft runs, points at the Blue Ocean Gear API.
    return integration.base_url or DEFAULT_BASE_URL


def _is_retryable(error: GearApiError) -> bool:
    """A network error, redirect, 429 or 5xx can work on a later run; a 4xx refusal won't."""
    code = error.status_code
    return code is None or code < 400 or code == 429 or code >= 500


async def action_auth(integration: Integration, action_config: AuthenticateConfig) -> Dict:
    """Check that the Blue Ocean Gear username and password work."""
    async with BlueOceanGearClient(base_url=_api_url(integration)) as client:
        try:
            await client.login(action_config.username, action_config.password.get_secret_value())
        except BlueOceanGearAuthError:
            return {"valid_credentials": False}
        except BlueOceanGearError as e:
            return {"valid_credentials": None, "error": str(e)}
    return {"valid_credentials": True}


def _get_auth_config(integration: Integration) -> AuthenticateConfig:
    auth_config = find_config_for_action(configurations=integration.configurations, action_id="auth")
    if not auth_config:
        raise ValueError(f"Integration {integration.id} has no Blue Ocean Gear sign-in settings.")
    return AuthenticateConfig.parse_obj(auth_config.data)


async def _read_updates(
    client: BlueOceanGearClient, username: str, password: str, cursor: Optional[int]
) -> tuple[List[BuoyMessage], Optional[int]]:
    """Read pages of updates until one comes back empty, as Blue Ocean Gear asks. Signs in again on a 401."""
    messages: List[BuoyMessage] = []
    while True:
        try:
            page = await client.get_updates(since=cursor)
        except BlueOceanGearAuthError:
            await client.login(username, password)
            page = await client.get_updates(since=cursor)
        if not page.messages:
            if page.since_cursor is not None:
                cursor = page.since_cursor
            break
        messages.extend(page.messages)
        if page.since_cursor is None or page.since_cursor == cursor:
            break
        cursor = page.since_cursor
    return messages, cursor


@activity_logger()
@crontab_schedule("*/2 * * * *")  # same schedule as the rmwHUB runner
async def action_pull_gear(integration: Integration, action_config: PullGearConfiguration) -> Dict:
    """Read new buoy positions from Blue Ocean Gear and post them to the EarthRanger Buoy gear endpoint."""
    auth_config = _get_auth_config(integration)
    integration_id = str(integration.id)
    state = await state_manager.get_state(integration_id, PULL_ACTION_ID)
    saved_cursor = state.get("since_cursor")
    password = auth_config.password.get_secret_value()

    async with BlueOceanGearClient(base_url=_api_url(integration)) as bog_client:
        await bog_client.login(auth_config.username, password)
        messages, cursor = await _read_updates(
            bog_client, auth_config.username, password, saved_cursor
        )

    sent, failed, payloads, retry_later = 0, [], [], False
    async with GearApiClient(
        er_site=action_config.er_site, er_token=action_config.er_token.get_secret_value()
    ) as gear_client:
        if messages:
            # Same as rmwHUB: read the deployed and hauled gear already in EarthRanger before deciding.
            er_gears = await gear_client.get_gears(state="deployed") + await gear_client.get_gears(state="hauled")
            payloads = build_payloads(
                messages=messages, er_gears=er_gears, manufacturer_name=action_config.manufacturer_name
            )
        for buoy_id, payload in payloads:
            try:
                await gear_client.send_gear(payload)
            except GearApiError as e:
                logger.warning(f"Gear endpoint refused buoy {buoy_id}: {e}")
                failed.append({"buoy_id": buoy_id, "status_code": e.status_code, "error": e.body[:300]})
                retry_later = retry_later or _is_retryable(e)
                continue
            sent += 1

    # Keep the old cursor when a send can work later, so the next run reads those reports again.
    # Buoys already sent are skipped then, because EarthRanger has them at the same location.
    if not retry_later:
        await state_manager.set_state(integration_id, PULL_ACTION_ID, {"since_cursor": cursor})

    if failed:
        await log_action_activity(
            integration_id=integration.id,
            action_id=PULL_ACTION_ID,
            level=LogLevel.WARNING,
            title=f"EarthRanger didn't accept {len(failed)} of {len(payloads)} buoy updates.",
            data={"failed": failed},
        )

    return {"messages_read": len(messages), "gear_updates_sent": sent, "gear_updates_failed": len(failed)}
