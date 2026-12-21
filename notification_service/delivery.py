import logging
import os
import smtplib
from email.message import EmailMessage


logger = logging.getLogger("notification_service.delivery")


class DeliveryError(Exception):
    """Raised when a notification could not be delivered."""


def get_email_recipient(patient_id):
    if "@" in patient_id:
        return patient_id
    return f"{patient_id}@fieldclinic.local"


def send_email_notification(notification):
    smtp_host = os.getenv("SMTP_HOST", "localhost")
    smtp_port = int(os.getenv("SMTP_PORT", "1025"))
    smtp_from = os.getenv(
        "SMTP_FROM",
        "clinic-notifications@fieldclinic.local"
    )
    recipient = get_email_recipient(notification.patient_id)

    email = EmailMessage()
    email["Subject"] = (
        f"Field Clinic Notification - {notification.event_type} - "
        f"Turn {notification.turn_number}"
    )
    email["From"] = smtp_from
    email["To"] = recipient
    email.set_content(notification.message)

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as smtp:
            smtp.send_message(email)
    except (OSError, smtplib.SMTPException) as error:
        raise DeliveryError(f"Email delivery failed: {error}") from error

    logger.info(
        "Email notification sent event_id=%s event_type=%s to=%s",
        notification.event_id,
        notification.event_type,
        recipient
    )
    print(
        f"[EMAIL NOTIFICATION] event={notification.event_type} "
        f"event_id={notification.event_id} "
        f"patient={notification.patient_id} "
        f"to={recipient} "
        f"clinic={notification.clinic_id} "
        f"turn={notification.turn_number} | "
        f"{notification.message}"
    )
    return "email"


def send_console_notification(notification):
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


def send_notification(notification):
    """
    Deliver a notification through the configured channel.

    Supported channels:
    - email: send a real email through SMTP (Mailpit in Docker Compose)
    - console: simulated delivery through console and logs (default)
    """
    if os.getenv("NOTIFICATION_SIMULATE_FAILURE", "false").lower() == "true":
        raise DeliveryError("Simulated delivery failure")

    channel = os.getenv("NOTIFICATION_CHANNEL", "console").strip().lower()

    if channel == "email":
        return send_email_notification(notification)

    return send_console_notification(notification)
