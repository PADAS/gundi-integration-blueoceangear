from datetime import datetime, timezone
from typing import List, Optional

import pydantic


class BuoyMessage(pydantic.BaseModel):
    """One position report from a Blue Ocean Gear buoy. The API only returns messages with a GPS fix."""

    buoy_id: str
    time: datetime
    position_latitude: float
    position_longitude: float
    water_temperature_mean: Optional[float] = None

    class Config:
        extra = pydantic.Extra.allow

    @pydantic.validator("buoy_id", pre=True)
    def _buoy_id_as_str(cls, value):
        return str(value)

    @pydantic.validator("time")
    def _time_in_utc(cls, value: datetime) -> datetime:
        # The API sends UTC times without an offset ("2026-04-02 17:06:52").
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class UpdatesPage(pydantic.BaseModel):
    messages: List[BuoyMessage]
    since_cursor: Optional[int] = None
