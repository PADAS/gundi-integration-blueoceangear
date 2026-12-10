from datetime import datetime
from typing import List, Optional
from uuid import UUID

import pydantic


class DeviceLocation(pydantic.BaseModel):
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class BuoyDevice(pydantic.BaseModel):
    device_id: str
    mfr_device_id: Optional[str] = None
    location: Optional[DeviceLocation] = None
    last_updated: Optional[datetime] = None
    last_deployed: Optional[datetime] = None


class BuoyGear(pydantic.BaseModel):
    """A gear set as returned by GET /api/v1.0/gear/."""

    id: UUID
    status: str
    manufacturer: str
    last_updated: Optional[datetime] = None
    devices: List[BuoyDevice] = []
