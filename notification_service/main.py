from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Depends
from sqlalchemy.orm import Session

from notification_service.database import SessionLocal, init_db
from notification_service.models import Notification
from notification_service.schemas import (
    HealthResponse,
    NotificationListResponse,
    NotificationResponse
)


@asynccontextmanager
async def lifespan(app):
    init_db()
    yield


app = FastAPI(
    title="Field Clinic Notification Service",
    description="Store and expose notifications created from clinic events",
    version="1.0.0",
    lifespan=lifespan
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def serialize_notification(notification):
    return {
        "id": notification.id,
        "event_id": notification.event_id,
        "event_type": notification.event_type,
        "booking_id": notification.booking_id,
        "patient_id": notification.patient_id,
        "clinic_id": notification.clinic_id,
        "clinic_name": notification.clinic_name,
        "booking_date": (
            notification.booking_date.isoformat()
            if notification.booking_date
            else None
        ),
        "turn_number": notification.turn_number,
        "channel": notification.channel,
        "message": notification.message,
        "status": notification.status,
        "attempts": notification.attempts,
        "last_error": notification.last_error,
        "created_at": (
            notification.created_at.isoformat()
            if notification.created_at
            else None
        ),
        "sent_at": (
            notification.sent_at.isoformat()
            if notification.sent_at
            else None
        )
    }


@app.get("/", response_model=HealthResponse)
def home():
    return {
        "message": "Field Clinic Notification Service is running"
    }


@app.get("/notifications", response_model=NotificationListResponse)
def list_notifications(
    patient_id: str = None,
    clinic_id: str = None,
    status: str = None,
    event_type: str = None,
    db: Session = Depends(get_db)
):
    query = db.query(Notification)

    if patient_id is not None:
        query = query.filter(
            Notification.patient_id == patient_id
        )
    if clinic_id is not None:
        query = query.filter(
            Notification.clinic_id == clinic_id
        )
    if status is not None:
        query = query.filter(
            Notification.status == status
        )
    if event_type is not None:
        query = query.filter(
            Notification.event_type == event_type
        )

    notifications = query.order_by(Notification.id).all()

    return {
        "count": len(notifications),
        "notifications": [
            serialize_notification(item)
            for item in notifications
        ]
    }


@app.get(
    "/notifications/{notification_id}",
    response_model=NotificationResponse,
    responses={404: {"description": "Notification not found"}}
)
def get_notification(
    notification_id: int,
    db: Session = Depends(get_db)
):
    notification = db.query(Notification).filter(
        Notification.id == notification_id
    ).first()

    if not notification:
        raise HTTPException(
            status_code=404,
            detail="Notification not found"
        )

    return serialize_notification(notification)
