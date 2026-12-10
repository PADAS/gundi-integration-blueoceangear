from datetime import datetime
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


class UpdatesPage(pydantic.BaseModel):
    messages: List[BuoyMessage]
    since_cursor: Optional[int] = None
