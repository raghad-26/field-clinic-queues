# Notification Service

Consumes clinic events from RabbitMQ, stores a notification for each event
in PostgreSQL, and exposes the stored notifications through a small FastAPI
service.

## Components

| Component | Compose service | Description |
| --- | --- | --- |
| Notification API | `notification_service` | FastAPI on port `8002`, reads notifications from PostgreSQL |
| Notification Consumer | `notification_consumer` | `python -m notification_service.consumer`, consumes events from RabbitMQ |

Both containers use `notification_service/Dockerfile` and share the
`notifications` table created in the existing `field_clinic_db` database.

## Events Consumed

The consumer reads from the durable queue `clinic.notifications` (declared by
the Outbox Publisher) which is bound to the topic exchange `clinic.events`
with routing key `clinic.*`.

Expected message format:

```json
{
  "event_id": 1,
  "event_type": "booking_created",
  "payload": {
    "id": 1,
    "patient_id": "PAT001",
    "clinic_id": "C001",
    "booking_date": "2026-12-20",
    "turn_number": 1,
    "status": "waiting"
  },
  "created_at": "2026-12-20T10:00:00+00:00"
}
```

Supported event types:

- `booking_created`
- `booking_cancelled`
- `patient_called`

Note: `booking_created` carries the booking identifier in `id`, while
`booking_cancelled` and `patient_called` use `booking_id`. Both are normalized
into the `booking_id` column.

## Processing Rules

1. Message is parsed and validated. Invalid JSON, unsupported event types, or
   missing required fields are sent to `clinic.notifications.dlq` and acknowledged.
2. The notification is stored in `notifications` with a unique `event_id`.
   A repeated `event_id` is ignored (idempotent consumer for at-least-once delivery).
3. Delivery is simulated through `delivery.send_notification()` (console + logs).
   The notification is marked `sent` with `sent_at`.
4. On failure, the notification is marked `failed`, and the message is published
   to the retry queue `clinic.notifications.retry` with `x-retry-count`.
   After the TTL expires, RabbitMQ dead-letters the message back to
   `clinic.notifications`.
5. After `NOTIFICATION_MAX_RETRY_ATTEMPTS` failed attempts, the notification is
   marked `dead_lettered` and the message is published to `clinic.notifications.dlq`.

Set `NOTIFICATION_SIMULATE_FAILURE=true` to simulate delivery failures.

## API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/` | Service health check |
| GET | `/notifications` | List notifications (filters: `patient_id`, `clinic_id`, `status`, `event_type`) |
| GET | `/notifications/{notification_id}` | Get one notification |

Swagger documentation: `http://localhost:8002/docs`

## Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `DATABASE_URL` | local `field_clinic_db` URL | PostgreSQL connection string |
| `RABBITMQ_HOST` | `localhost` | RabbitMQ host |
| `RABBITMQ_PORT` | `5672` | RabbitMQ AMQP port |
| `RABBITMQ_USER` | `clinic_user` | RabbitMQ username |
| `RABBITMQ_PASSWORD` | `clinic_dev_password` | RabbitMQ password |
| `NOTIFICATION_MAX_RETRY_ATTEMPTS` | `3` | Attempts before sending to DLQ |
| `NOTIFICATION_RETRY_DELAY_MS` | `5000` | Retry queue TTL in milliseconds |
| `NOTIFICATION_SIMULATE_FAILURE` | `false` | Simulate delivery failure for testing |

## Running

The services are added to the root `compose.yaml`:

```bash
docker compose up --build -d
```

Check notifications:

```bash
curl http://localhost:8002/notifications
```

## Tests

The notification tests are self-contained (in-memory SQLite, no RabbitMQ or
PostgreSQL needed):

```bash
pytest tests/test_notification_service.py -q
```
