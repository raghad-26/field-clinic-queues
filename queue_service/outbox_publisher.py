
import json
import os
import time
from datetime import datetime, timezone

import pika
from sqlalchemy import text

from queue_service.database import SessionLocal


RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "localhost")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
RABBITMQ_USER = os.getenv("RABBITMQ_USER", "clinic_user")
RABBITMQ_PASSWORD = os.getenv(
    "RABBITMQ_PASSWORD",
    "clinic_dev_password"
)

EXCHANGE_NAME = "clinic.events"
QUEUE_NAME = "clinic.notifications"
POLL_INTERVAL = float(os.getenv("OUTBOX_POLL_INTERVAL", "2"))

BACKOFF_INITIAL = 1
BACKOFF_MAX = 30

ROUTING_KEYS = {
    "booking_created": "clinic.booking_created",
    "booking_cancelled": "clinic.booking_cancelled",
    "patient_called": "clinic.patient_called",
}


def create_rabbitmq_connection():
    credentials = pika.PlainCredentials(
        RABBITMQ_USER,
        RABBITMQ_PASSWORD
    )

    parameters = pika.ConnectionParameters(
        host=RABBITMQ_HOST,
        port=RABBITMQ_PORT,
        credentials=credentials,
        heartbeat=60,
        blocked_connection_timeout=30,
        connection_attempts=3,
        retry_delay=2
    )

    return pika.BlockingConnection(parameters)


def setup_rabbitmq(channel):
    channel.exchange_declare(
        exchange=EXCHANGE_NAME,
        exchange_type="topic",
        durable=True
    )

    channel.queue_declare(
        queue=QUEUE_NAME,
        durable=True
    )

    channel.queue_bind(
        exchange=EXCHANGE_NAME,
        queue=QUEUE_NAME,
        routing_key="clinic.*"
    )

    channel.confirm_delivery()


def publish_event(channel, event):
    routing_key = ROUTING_KEYS.get(event.event_type)

    if routing_key is None:
        raise ValueError(
            f"Unsupported event type: {event.event_type}"
        )

    message = {
        "event_id": event.id,
        "event_type": event.event_type,
        "payload": event.payload,
        "created_at": event.created_at.isoformat()
    }

    channel.basic_publish(
        exchange=EXCHANGE_NAME,
        routing_key=routing_key,
        body=json.dumps(message),
        properties=pika.BasicProperties(
            delivery_mode=2,
            content_type="application/json",
            message_id=str(event.id),
            type=event.event_type
        ),
        mandatory=True
    )


def process_pending_events():
    db = SessionLocal()

    try:
        event = db.execute(
            text("""
                SELECT id, event_type, payload, created_at
                FROM outbox_events
                WHERE status = 'pending'
                ORDER BY id
                FOR UPDATE SKIP LOCKED
                LIMIT 1
            """)
        ).first()

        if event is None:
            db.rollback()
            return False

        event_id = event.id
        connection = None

        try:
            connection = create_rabbitmq_connection()
            channel = connection.channel()

            setup_rabbitmq(channel)

            class Event:
                pass

            message_event = Event()
            message_event.id = event.id
            message_event.event_type = event.event_type
            message_event.payload = event.payload
            message_event.created_at = event.created_at

            publish_event(channel, message_event)

            db.execute(
                text("""
                    UPDATE outbox_events
                    SET status = 'published',
                        attempts = attempts + 1,
                        published_at = :published_at
                    WHERE id = :event_id
                """),
                {
                    "published_at": datetime.now(timezone.utc),
                    "event_id": event_id
                }
            )

            db.commit()

            print(f"Published event {event_id}")
            return True

        except Exception:
            db.rollback()

            with db.begin():
                db.execute(
                    text("""
                        UPDATE outbox_events
                        SET attempts = attempts + 1
                        WHERE id = :event_id
                    """),
                    {"event_id": event_id}
                )

            raise

        finally:
            if connection is not None and connection.is_open:
                connection.close()

    finally:
        db.close()


def run_publisher():
    print("Outbox Publisher started")

    retry_delay = BACKOFF_INITIAL

    while True:
        try:
            processed = process_pending_events()

            if processed:
                retry_delay = BACKOFF_INITIAL
            else:
                retry_delay = BACKOFF_INITIAL
                time.sleep(POLL_INTERVAL)

        except Exception as error:
            print(f"Publisher error: {error}")
            print(f"Retrying in {retry_delay} seconds...")

            time.sleep(retry_delay)

            retry_delay = min(
                retry_delay * 2,
                BACKOFF_MAX
            )


if __name__ == "__main__":
    run_publisher()
