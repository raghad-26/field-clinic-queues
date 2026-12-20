import logging
import os


logger = logging.getLogger("notification_service.delivery")


class DeliveryError(Exception):
    """Raised when a notification could not be delivered."""


def send_notification(notification):
    """
    Simulated delivery channel.

    The notification is already stored in PostgreSQL, so this function
    only simulates sending it (console + logs). It can be replaced later
    by a real SMS/email provider without changing the rest of the service.
    """
    if os.getenv("NOTIFICATION_SIMULATE_FAILURE", "false").lower() == "true":
        raise DeliveryError("Simulated delivery failure")

    logger.info(
        "Sending notification event_id=%s event_type=%s patient_id=%s",
        notification.event_id,
        notification.event_type,
        notification.patient_id
    )
    print(
        f"[NOTIFICATION] event={notification.event_type} "
        f"event_id={notification.event_id} "
        f"patient={notification.patient_id} "
        f"clinic={notification.clinic_id} "
        f"turn={notification.turn_number} | "
        f"{notification.message}"
    )

    return "console"
