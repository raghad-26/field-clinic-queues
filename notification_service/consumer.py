import json
import logging
import time

import pika

from notification_service import config
from notification_service.database import SessionLocal, init_db
from notification_service.handlers import InvalidEventError
from notification_service.service import (
    decode_event,
    mark_dead_lettered,
    process_event
)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
logger = logging.getLogger("notification_service.consumer")

BACKOFF_INITIAL = 1
BACKOFF_MAX = 30


def create_rabbitmq_connection():
    credentials = pika.PlainCredentials(
        config.RABBITMQ_USER,
        config.RABBITMQ_PASSWORD
    )

    parameters = pika.ConnectionParameters(
        host=config.RABBITMQ_HOST,
        port=config.RABBITMQ_PORT,
        credentials=credentials,
        heartbeat=60,
        blocked_connection_timeout=30,
        connection_attempts=3,
        retry_delay=2
    )

    return pika.BlockingConnection(parameters)


def setup_rabbitmq(channel):
    # Same durable exchange/queue/binding used by the Outbox Publisher
    channel.exchange_declare(
        exchange=config.EXCHANGE_NAME,
        exchange_type="topic",
        durable=True
    )

    channel.queue_declare(
        queue=config.QUEUE_NAME,
        durable=True
    )

    channel.queue_bind(
        exchange=config.EXCHANGE_NAME,
        queue=config.QUEUE_NAME,
        routing_key="clinic.*"
    )

    # Delayed retry queue: messages stay until the TTL expires,
    # then are dead-lettered back to the main queue
    channel.queue_declare(
        queue=config.RETRY_QUEUE_NAME,
        durable=True,
        arguments={
            "x-message-ttl": config.RETRY_DELAY_MS,
            "x-dead-letter-exchange": "",
            "x-dead-letter-routing-key": config.QUEUE_NAME
        }
    )

    channel.queue_declare(
        queue=config.DLQ_NAME,
        durable=True
    )

    channel.basic_qos(prefetch_count=1)


def publish_message(channel, routing_key, body, headers):
    if not isinstance(body, bytes):
        body = json.dumps(body).encode("utf-8")

    channel.basic_publish(
        exchange="",
        routing_key=routing_key,
        body=body,
        properties=pika.BasicProperties(
            delivery_mode=2,
            content_type="application/json",
            headers=headers
        )
    )


def process_message(
    channel,
    body,
    headers=None,
    db=None,
    sender=None,
    max_attempts=None
):
    """
    Process one RabbitMQ message and route it on failure.

    Returns one of: processed, duplicate, retried, dead_lettered.
    """
    headers = dict(headers or {})
    if max_attempts is None:
        max_attempts = config.MAX_RETRY_ATTEMPTS

    owns_session = db is None
    if owns_session:
        db = SessionLocal()

    event = None

    try:
        try:
            event = decode_event(body)
            notification, created = process_event(
                db,
                event,
                sender=sender
            )
            return "processed" if created else "duplicate"

        except (InvalidEventError, ValueError) as error:
            # Permanent error: malformed or unsupported message
            logger.warning("Invalid message sent to DLQ: %s", error)
            publish_message(
                channel,
                config.DLQ_NAME,
                body,
                {
                    **headers,
                    "x-error": str(error)[:1000]
                }
            )
            return "dead_lettered"

        except Exception as error:
            retry_count = int(headers.get("x-retry-count", 0))
            next_attempt = retry_count + 1

            if next_attempt >= max_attempts:
                logger.error(
                    "Event failed after %s attempts, sending to DLQ: %s",
                    next_attempt,
                    error
                )

                event_id = (
                    event.get("event_id")
                    if isinstance(event, dict)
                    else None
                )
                try:
                    mark_dead_lettered(db, event_id, str(error))
                except Exception:
                    logger.exception("Could not update notification status")
                    db.rollback()

                publish_message(
                    channel,
                    config.DLQ_NAME,
                    body,
                    {
                        **headers,
                        "x-retry-count": next_attempt,
                        "x-error": str(error)[:1000]
                    }
                )
                return "dead_lettered"

            logger.warning(
                "Processing failed (attempt %s/%s), scheduling retry: %s",
                next_attempt,
                max_attempts,
                error
            )
            publish_message(
                channel,
                config.RETRY_QUEUE_NAME,
                body,
                {
                    **headers,
                    "x-retry-count": next_attempt,
                    "x-error": str(error)[:1000]
                }
            )
            return "retried"

    finally:
        if owns_session:
            db.close()


def on_message(channel, method, properties, body):
    headers = (
        properties.headers
        if properties is not None and properties.headers
        else {}
    )

    try:
        outcome = process_message(channel, body, headers=headers)
    except Exception:
        logger.exception("Could not handle message, requeueing it")
        channel.basic_nack(
            delivery_tag=method.delivery_tag,
            requeue=True
        )
        return

    message_id = getattr(properties, "message_id", None)
    logger.info(
        "Message %s handled: %s",
        message_id,
        outcome
    )
    channel.basic_ack(delivery_tag=method.delivery_tag)


def run_consumer():
    init_db()

    retry_delay = BACKOFF_INITIAL

    while True:
        connection = None

        try:
            connection = create_rabbitmq_connection()
            channel = connection.channel()
            setup_rabbitmq(channel)

            channel.basic_consume(
                queue=config.QUEUE_NAME,
                on_message_callback=on_message,
                auto_ack=False
            )

            logger.info(
                "Notification consumer started, waiting for events on %s",
                config.QUEUE_NAME
            )
            retry_delay = BACKOFF_INITIAL
            channel.start_consuming()

        except KeyboardInterrupt:
            logger.info("Notification consumer stopped")
            break

        except Exception as error:
            logger.error(
                "Consumer error: %s. Retrying in %s seconds...",
                error,
                retry_delay
            )
            time.sleep(retry_delay)
            retry_delay = min(retry_delay * 2, BACKOFF_MAX)

        finally:
            if connection is not None and connection.is_open:
                try:
                    connection.close()
                except Exception:
                    pass


if __name__ == "__main__":
    run_consumer()
