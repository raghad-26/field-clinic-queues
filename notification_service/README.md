# Notification Service

Consumes clinic events from RabbitMQ, stores a notification for each event
in PostgreSQL, delivers notifications through email or console, and exposes
the stored notifications through a small FastAPI service.

## Components

| Component | Compose service | Description |
| --- | --- | --- |
| Notification API | `notification_service` | FastAPI on port `8002`, reads notifications from PostgreSQL |
| Notification Consumer | `notification_consumer` | `python -m notification_service.consumer`, consumes events from RabbitMQ |
| Notification Migration | `notification_migrate` | Runs Alembic migrations for the Notification Service database |
| Mailpit | `mailpit` | Local SMTP server (`1025`) and web inbox (`8025`) for real email delivery |

Both application containers use `notification_service/Dockerfile` and use the
`notifications` table in the dedicated `notification_db` database.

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
    "clinic_name": "Clinic A",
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

`clinic_name` is optional. When present, notification messages use the clinic
name instead of the clinic identifier; otherwise they fall back to `clinic_id`.

## Processing Rules

1. Message is parsed and validated. Invalid JSON, unsupported event types, or
   missing required fields are sent to `clinic.notifications.dlq` and acknowledged.
2. The notification is stored in `notifications` with a unique `event_id`.
   A repeated `event_id` is ignored (idempotent consumer for at-least-once delivery).
3. Delivery uses `delivery.send_notification()`:
   - `NOTIFICATION_CHANNEL=email`: sends a real email through SMTP
     (Mailpit in Docker Compose). Recipients are `<patient_id>@fieldclinic.local`
     unless `patient_id` is already an email address.
   - `NOTIFICATION_CHANNEL=console` (default): logs the notification to the
     console and application logs.
   The notification is marked `sent` with `sent_at` and the actual channel.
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

## Database Migrations

Alembic configuration lives in `notification_service/alembic.ini` and
`notification_service/migrations/`. In Docker Compose, the one-time
`notification_migrate` service applies migrations before the Notification API
and Consumer start.

## Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `DATABASE_URL` | local `notification_db` URL | PostgreSQL connection string |
| `RABBITMQ_HOST` | `localhost` | RabbitMQ host |
| `RABBITMQ_PORT` | `5672` | RabbitMQ AMQP port |
| `RABBITMQ_USER` | `clinic_user` | RabbitMQ username |
| `RABBITMQ_PASSWORD` | `clinic_dev_password` | RabbitMQ password |
| `NOTIFICATION_MAX_RETRY_ATTEMPTS` | `3` | Attempts before sending to DLQ |
| `NOTIFICATION_RETRY_DELAY_MS` | `5000` | Retry queue TTL in milliseconds |
| `NOTIFICATION_SIMULATE_FAILURE` | `false` | Simulate delivery failure for testing |
| `NOTIFICATION_CHANNEL` | `console` | Delivery channel: `console` or `email` |
| `SMTP_HOST` | `localhost` | SMTP server host for email delivery |
| `SMTP_PORT` | `1025` | SMTP server port |
| `SMTP_FROM` | `clinic-notifications@fieldclinic.local` | Sender email address |

In Docker Compose, the consumer uses `NOTIFICATION_CHANNEL=email` with
`SMTP_HOST=mailpit` and `SMTP_PORT=1025`.

## Running

The services are added to the root `compose.yaml`:

```bash
docker compose up --build -d
```

Check notifications:

```bash
curl http://localhost:8002/notifications
```

Check delivered emails in Mailpit:

http://localhost:8025

## Tests

The notification tests are self-contained (in-memory SQLite, no RabbitMQ or
PostgreSQL needed):

```bash
pytest tests/test_notification_service.py -q
```
