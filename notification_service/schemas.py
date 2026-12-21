from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    event_type: str
    booking_id: Optional[int] = None
    patient_id: str
    clinic_id: str
    clinic_name: Optional[str] = None
    booking_date: Optional[date] = None
    turn_number: Optional[int] = None
    channel: str
    message: str
    status: str
    attempts: int
    last_error: Optional[str] = None
    created_at: Optional[datetime] = None
    sent_at: Optional[datetime] = None


class NotificationListResponse(BaseModel):
    count: int
    notifications: list[NotificationResponse]


class HealthResponse(BaseModel):
    message: str
