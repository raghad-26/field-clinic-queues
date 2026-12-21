from datetime import date


SUPPORTED_EVENT_TYPES = (
    "booking_created",
    "booking_cancelled",
    "patient_called",
)


class InvalidEventError(ValueError):
    """Raised when an event message is malformed or unsupported."""


def validate_event(event):
    if not isinstance(event, dict):
        raise InvalidEventError("Event message must be a JSON object")

    event_id = event.get("event_id")
    if not isinstance(event_id, int) or isinstance(event_id, bool):
        raise InvalidEventError("Event is missing a valid event_id")

    event_type = event.get("event_type")
    if event_type not in SUPPORTED_EVENT_TYPES:
        raise InvalidEventError(
            f"Unsupported event type: {event_type}"
        )

    payload = event.get("payload")
    if not isinstance(payload, dict):
        raise InvalidEventError("Event is missing a valid payload")

    for field in ("patient_id", "clinic_id"):
        value = payload.get(field)
        if not isinstance(value, str) or not value.strip():
            raise InvalidEventError(
                f"Event payload is missing {field}"
            )

    return {
        "event_id": event_id,
        "event_type": event_type,
        "payload": payload,
    }


def get_booking_id(payload):
    # booking_created uses "id", the other events use "booking_id"
    booking_id = payload.get("booking_id", payload.get("id"))
    if isinstance(booking_id, int) and not isinstance(booking_id, bool):
        return booking_id
    return None


def parse_booking_date(value):
    if not isinstance(value, str):
        return None

    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def build_message(event_type, payload):
    clinic_id = payload["clinic_id"]
    clinic_label = payload.get("clinic_name") or clinic_id
    patient_id = payload["patient_id"]
    turn_number = payload.get("turn_number")
    booking_date = payload.get("booking_date", "")

    if event_type == "booking_created":
        return (
            f"تم تأكيد حجزك في العيادة {clinic_label} بتاريخ {booking_date}. "
            f"رقم دورك هو {turn_number} يا {patient_id}."
        )

    if event_type == "booking_cancelled":
        return (
            f"تم إلغاء حجزك في العيادة {clinic_label} بتاريخ {booking_date} "
            f"(رقم الدور {turn_number}) يا {patient_id}."
        )

    if event_type == "patient_called":
        return (
            f"حان دورك يا {patient_id}! رقم دورك {turn_number} "
            f"في العيادة {clinic_label}. الرجاء التوجه إلى العيادة."
        )

    raise InvalidEventError(
        f"Unsupported event type: {event_type}"
    )
