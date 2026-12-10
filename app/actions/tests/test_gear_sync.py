import uuid
from datetime import datetime, timedelta, timezone

from app.actions.blueoceangear import BuoyMessage
from app.actions.buoy import BuoyDevice, BuoyGear, DeviceLocation
from app.actions.gear_sync import build_payloads, device_id_for

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
DEPLOYED_AT = datetime(2026, 12, 1, tzinfo=timezone.utc)


def msg(buoy_id, hours_ago, lat=42.0, lon=-70.0):
    return BuoyMessage(
        buoy_id=buoy_id,
        time=NOW - timedelta(hours=hours_ago),
        position_latitude=lat,
        position_longitude=lon,
        water_temperature_mean=10.0,
    )


def er_gear(buoy_id, status="deployed", lat=42.0, lon=-70.0, set_id=None):
    return BuoyGear(
        id=set_id or uuid.uuid4(),
        status=status,
        manufacturer="Blue Ocean Gear",
        devices=[
            BuoyDevice(
                device_id=device_id_for(buoy_id),
                mfr_device_id=buoy_id,
                location=DeviceLocation(latitude=lat, longitude=lon),
                last_deployed=DEPLOYED_AT,
                last_updated=DEPLOYED_AT,
            )
        ],
    )


def build(messages, er_gears=None):
    return build_payloads(messages=messages, er_gears=er_gears or [], manufacturer_name="Blue Ocean Gear")


class TestBuildPayloads:
    def test_buoy_not_in_earthranger_starts_a_new_deployed_single_set(self):
        [(buoy_id, payload)] = build([msg("1803", 5, lat=1.0), msg("1803", 1, lat=2.0)])
        device = payload["devices"][0]

        assert buoy_id == "1803"
        uuid.UUID(payload["set_id"])
        assert payload["set_display_id"] == "1803"
        assert payload["deployment_type"] == "single"
        assert payload["manufacturer_name"] == "Blue Ocean Gear"
        assert payload["devices_in_set"] == 1
        assert device["device_id"] == device_id_for("1803")
        assert device["mfr_device_id"] == "1803"
        assert device["device_status"] == "deployed"
        assert device["location"] == {"latitude": 2.0, "longitude": -70.0}
        deployed = (NOW - timedelta(hours=5)).isoformat()
        assert device["last_deployed"] == deployed
        assert device["recorded_at"] == deployed
        assert payload["initial_deployment_date"] == deployed
        assert device["last_updated"] == (NOW - timedelta(hours=1)).isoformat()

    def test_buoy_already_in_earthranger_is_shown_under_its_buoy_number(self):
        [(_, payload)] = build([msg("1803", 1, lat=3.0)], [er_gear("1803", lat=1.0)])

        assert payload["set_display_id"] == "1803"

    def test_buoy_deployed_in_earthranger_keeps_its_set_and_deploy_time(self):
        gear = er_gear("1803", lat=1.0)
        [(_, payload)] = build([msg("1803", 1, lat=2.0)], [gear])
        device = payload["devices"][0]

        assert payload["set_id"] == str(gear.id)
        assert device["last_deployed"] == DEPLOYED_AT.isoformat()
        assert device["recorded_at"] == DEPLOYED_AT.isoformat()
        assert device["last_updated"] == (NOW - timedelta(hours=1)).isoformat()

    def test_report_at_the_same_location_as_earthranger_is_skipped(self):
        assert build([msg("1803", 1, lat=42.00005)], [er_gear("1803", lat=42.0)]) == []

    def test_buoy_on_a_hauled_set_is_sent_as_deployed_on_that_set_from_its_first_new_report(self):
        gear = er_gear("1803", status="hauled")
        [(_, payload)] = build([msg("1803", 3), msg("1803", 1)], [gear])
        device = payload["devices"][0]

        assert payload["set_id"] == str(gear.id)
        assert device["device_status"] == "deployed"
        assert device["last_deployed"] == (NOW - timedelta(hours=3)).isoformat()

    def test_deployed_set_is_preferred_over_a_hauled_one(self):
        hauled = er_gear("1803", status="hauled")
        deployed = er_gear("1803", lat=1.0)
        [(_, payload)] = build([msg("1803", 1)], [hauled, deployed])

        assert payload["set_id"] == str(deployed.id)

    def test_never_sends_a_haul(self):
        payloads = build([msg("1803", 100), msg("1804", 1)], [er_gear("1805")])

        assert {p["devices"][0]["device_status"] for _, p in payloads} == {"deployed"}
        assert [b for b, _ in payloads] == ["1803", "1804"]

    def test_device_id_is_stable_per_buoy(self):
        assert device_id_for("1803") == device_id_for("1803")
        assert device_id_for("1803") != device_id_for("1804")
