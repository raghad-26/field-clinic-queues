 
from datetime import time
from typing import Optional

from pydantic import BaseModel, Field, ConfigDict


class ClinicCreate(BaseModel):
    clinic_id: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=150)
    location: str = Field(min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=500)


class ClinicUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    location: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=500)
    is_active: Optional[bool] = None


class ClinicResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    clinic_id: str
    name: str
    location: str
    description: Optional[str]
    is_active: bool


class WorkingHoursCreate(BaseModel):
    weekday: int = Field(ge=0, le=6)
    open_time: Optional[time] = None
    close_time: Optional[time] = None
    is_closed: bool = False


class WorkingHoursResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    clinic_id: str
    weekday: int
    open_time: Optional[time]
    close_time: Optional[time]
    is_closed: bool
