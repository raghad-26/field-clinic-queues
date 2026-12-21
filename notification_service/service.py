import json
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError

from notification_service import delivery
from notification_service.handlers import (
    build_message,
    get_booking_id,
    parse_booking_date,
    validate_event
)
from notification_service.models import Notification


class NotificationProcessingError(Exception):
    """Transient failure while processing a notification."""


def decode_event(body):
    try:
        if isinstance(body, bytes):
            body = body.decode("utf-8")
        if isinstance(body, str):
            return json.loads(body)
        return body
    except (ValueError, UnicodeDecodeError) as error:
        raise ValueError(f"Invalid JSON message: {error}") from error


def find_notification(db, event_id):
    return db.query(Notification).filter(
        Notification.event_id == event_id
    ).first()


def process_event(db, event, sender=None):
    """
    Create and deliver a notification for one event.

    Returns (notification, created) where created is False when the
    event was already processed (idempotent replay).
    """
    if sender is None:
        sender = delivery.send_notification

    validated = validate_event(event)
    event_id = validated["event_id"]
    event_type = validated["event_type"]
    payload = validated["payload"]

    existing = find_notification(db, event_id)
    if existing is not None and existing.status == "sent":
        return existing, False

    if existing is None:
        notification = Notification(
            event_id=event_id,
            event_type=event_type,
            booking_id=get_booking_id(payload),
            patient_id=payload["patient_id"],
            clinic_id=payload["clinic_id"],
            clinic_name=payload.get("clinic_name"),
            booking_date=parse_booking_date(
                payload.get("booking_date")
            ),
            turn_number=payload.get("turn_number"),
            channel="console",
            message=build_message(event_type, payload),
            status="pending",
            attempts=0
        )
        db.add(notification)

        try:
            db.commit()
        except IntegrityError:
            # Another consumer stored the same event concurrently
            db.rollback()
            notification = find_notification(db, event_id)
            if notification is None:
                raise
            if notification.status == "sent":
                return notification, False
    else:
        notification = existing

    notification.attempts += 1

    try:
        channel = sender(notification)
    except Exception as error:
        notification.status = "failed"
        notification.last_error = str(error)
        db.commit()
        raise NotificationProcessingError(str(error)) from error

    notification.status = "sent"
    notification.channel = channel or "console"
    notification.last_error = None
    notification.sent_at = datetime.now(timezone.utc)
    db.commit()

    return notification, True


def mark_dead_lettered(db, event_id, error):
    if not isinstance(event_id, int) or isinstance(event_id, bool):
        return

    notification = find_notification(db, event_id)
    if notification is None:
        return

    notification.status = "dead_lettered"
    notification.last_error = str(error)[:1000]
    db.commit()
