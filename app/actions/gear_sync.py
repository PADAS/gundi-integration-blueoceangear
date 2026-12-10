"""Turns Blue Ocean Gear position reports into EarthRanger Buoy gear payloads.

Follows the same rules as the rmwHUB action runner (gundi-integration-rmwhub, RmwHubAdapter.process_download)
and the das /api/v1.0/gear/ endpoint:

- EarthRanger is the record of what is already there: existing gear is read from GET /gear and each device is
  matched by device_id.
- A device already on a set in EarthRanger keeps that set_id. A device not in EarthRanger yet starts a new set.
- A report is skipped when the device is already deployed on that set at the same location (within
  LOCATION_TOLERANCE_DEGREES).
- Deploy payloads: last_deployed and recorded_at are the deploy time, last_updated is the newest report time,
  and initial_deployment_date is the deploy time.
- Hauls are sent only when the source reports a retrieval. Blue Ocean Gear position reports don't carry one,
  so this module never sends a haul.

Blue Ocean Gear buoy ids aren't UUIDs, so each buoy gets a fixed UUID (device_id_for) and its buoy id is sent
as mfr_device_id.
"""

import uuid
from typing import Dict, Iterable, List, Optional, Tuple

from .blueoceangear import BuoyMessage
from .buoy import BuoyDevice, BuoyGear

DEVICE_ID_NAMESPACE = uuid.UUID("8f6a3d0e-2b8e-4c39-9f0b-6b1d1e5a0b0c")
DEPLOYED = "deployed"

# Same tolerance as the rmwHUB runner: 0.0001 degrees is about 11 meters.
LOCATION_TOLERANCE_DEGREES = 0.0001


def device_id_for(buoy_id: str) -> str:
    return str(uuid.uuid5(DEVICE_ID_NAMESPACE, f"blueoceangear:{buoy_id}"))


def reports_per_buoy(messages: Iterable[BuoyMessage]) -> Dict[str, Tuple[BuoyMessage, BuoyMessage]]:
    """Return {buoy_id: (earliest report, newest report)}."""
    result: Dict[str, Tuple[BuoyMessage, BuoyMessage]] = {}
    for message in messages:
        if message.buoy_id not in result:
            result[message.buoy_id] = (message, message)
            continue
        first, last = result[message.buoy_id]
        result[message.buoy_id] = (
            message if message.time < first.time else first,
            message if message.time > last.time else last,
        )
    return result


def find_device(er_gears: Iterable[BuoyGear], device_id: str) -> Optional[Tuple[BuoyGear, BuoyDevice]]:
    """Find the gear set holding this device in EarthRanger, preferring a deployed set over a hauled one."""
    found: Optional[Tuple[BuoyGear, BuoyDevice]] = None
    for gear in er_gears:
        for device in gear.devices:
            if str(device.device_id).lower() != device_id:
                continue
            if gear.status == DEPLOYED:
                return gear, device
            if found is None:
                found = (gear, device)
    return found


def _same_location(device: BuoyDevice, latitude: float, longitude: float) -> bool:
    location = device.location
    return bool(
        location
        and location.latitude is not None
        and location.longitude is not None
        and abs(location.latitude - latitude) < LOCATION_TOLERANCE_DEGREES
        and abs(location.longitude - longitude) < LOCATION_TOLERANCE_DEGREES
    )


def build_payloads(
    *, messages: Iterable[BuoyMessage], er_gears: List[BuoyGear], manufacturer_name: str
) -> List[Tuple[str, dict]]:
    """Return [(buoy_id, gear payload)] for the buoys that need sending."""
    payloads: List[Tuple[str, dict]] = []
    for buoy_id, (first, last) in sorted(reports_per_buoy(messages).items()):
        device_id = device_id_for(buoy_id)
        match = find_device(er_gears, device_id)

        if match:
            gear, device = match
            if gear.status == DEPLOYED and _same_location(
                device, last.position_latitude, last.position_longitude
            ):
                continue
            set_id = str(gear.id)
            if gear.status == DEPLOYED and device.last_deployed:
                deployed_at = device.last_deployed
            else:
                deployed_at = first.time
        else:
            set_id = str(uuid.uuid4())
            deployed_at = first.time
        last_deployed = deployed_at.isoformat()
        # Same as rmwHUB: last_updated is the newest report time when it is later than the deploy time.
        last_updated = max(last.time, deployed_at).isoformat()

        device_additional_data = {"buoy_id": buoy_id}
        if last.water_temperature_mean is not None:
            device_additional_data["water_temperature_mean"] = last.water_temperature_mean

        payloads.append(
            (
                buoy_id,
                {
                    "deployment_type": "single",
                    "manufacturer_name": manufacturer_name,
                    "set_id": set_id,
                    # EarthRanger shows the set under Blue Ocean Gear's own buoy number.
                    "set_display_id": buoy_id,
                    "devices_in_set": 1,
                    "initial_deployment_date": last_deployed,
                    "devices": [
                        {
                            "device_id": device_id,
                            "mfr_device_id": buoy_id,
                            "last_deployed": last_deployed,
                            "last_updated": last_updated,
                            "recorded_at": last_deployed,
                            "device_status": DEPLOYED,
                            "location": {
                                "latitude": last.position_latitude,
                                "longitude": last.position_longitude,
                            },
                            "device_additional_data": device_additional_data,
                        }
                    ],
                },
            )
        )
    return payloads
