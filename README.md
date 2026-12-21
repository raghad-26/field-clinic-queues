# Field Clinic Queue Management System
 ## 1. Project Overview

The Field Clinic Queue Management System is a distributed application designed to organize patient queues in field clinics.

The system supports two field clinics:

- Clinic A
- Clinic B

Each clinic has an independent daily queue and its own turn numbers.

The main goals are to prevent duplicate bookings, maintain consistent queue data, and support reliable asynchronous communication between services.

## 2. System Architecture

The project follows a Microservices Architecture.

The system consists of three main services:

### Queue Service

Responsible for:
- Booking patient turns.
- Viewing clinic queues.
- Cancelling waiting bookings.
- Calling the next waiting patient.
- Preventing duplicate bookings and turn numbers.
- Supporting safe concurrent booking requests.
- Validating clinic availability through the Clinic Service.
- Validating clinic working hours and rejecting closed-day or past-date bookings.
- Storing the clinic name with each booking for clearer notifications.

### Clinic Service

Responsible for:
- Managing clinic information.
- Providing clinic details.
- Managing clinic working hours.
- Activating and deactivating clinics.

### Notification Service

Responsible for:
- Receiving events from RabbitMQ.
- Processing booking, cancellation, and patient-calling notifications.
- Storing notifications in PostgreSQL.
- Delivering notifications through email (Mailpit SMTP in Docker Compose) or console fallback.
- Exposing stored notifications through a REST API with Pydantic response models.
- Handling message failures, retries, and dead-letter messages.

### Shared Infrastructure

- **PostgreSQL:** Persistent database storage using a separate database for each service (`clinic_db`, `queue_db`, `notification_db`) plus `field_clinic_test_db` for tests.
- **RabbitMQ:** Asynchronous message communication.
- **Mailpit:** Local SMTP server and web inbox used to verify real email notification delivery.
- **Outbox Publisher:** Publishes events stored by the Queue Service to RabbitMQ.
- **Alembic:** Database schema migrations for all three services.

## 3. Technologies Used

- Python
- FastAPI
- Pydantic
- SQLAlchemy
- Alembic
- PostgreSQL
- RabbitMQ
- Mailpit (SMTP)
- Docker
- Docker Compose
- Pytest
- httpx

## 4. Queue Service Implementation

The Queue Service has been implemented using Python, FastAPI, and SQLAlchemy.

### Main Features

- Book a new patient turn.
- View the queue for a specific clinic and date.
- Cancel a waiting booking.
- Call the next waiting patient.
- Assign unique turn numbers within each clinic and date.
- Prevent duplicate patient bookings.
- Support idempotent booking requests.
- Validate clinic existence and active status through the Clinic Service with a bounded timeout, retries with exponential backoff, and a retry budget.
- Validate that the clinic is open on the requested weekday using the Clinic Service working-hours API.
- For same-day bookings, verify that the current time is inside the clinic working hours.
- Reject bookings with dates in the past.
- Create Outbox events for booking, cancellation, and patient-calling operations.
- Include the clinic name in booking responses and Outbox event payloads.

### API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | Check service availability |
| POST | `/queues/book` | Book a patient turn |
| GET | `/queues/{clinic_id}` | View a clinic queue |
| DELETE | `/queues/bookings/{booking_id}` | Cancel a booking |
| POST | `/queues/{clinic_id}/call-next` | Call the next waiting patient |

### Idempotency

The booking endpoint requires an `Idempotency-Key` header.

The service stores the request key, request hash, and original response in PostgreSQL.

If the same request is retried with the same key, the previously saved response is returned instead of creating another booking.

If the same key is reused with different booking data, the service rejects the request.

### Concurrency Control

PostgreSQL advisory locks are used to coordinate concurrent booking requests.

Database transactions and unique constraints provide additional protection against duplicate patient bookings and duplicate turn numbers.

The service was tested using two instances connected to the same PostgreSQL database.

## 5. Clinic Service Implementation

The Clinic Service has been implemented using Python, FastAPI, Pydantic, and SQLAlchemy.

### Main Features

- Create new clinics.
- List registered clinics.
- Retrieve clinic details.
- Update clinic information and active status.
- Add, update, and retrieve clinic working hours.
- Validate working-hour configurations.

### API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | Check service availability |
| POST | `/clinics` | Create a clinic |
| GET | `/clinics` | List clinics |
| GET | `/clinics/{clinic_id}` | Retrieve clinic details |
| PATCH | `/clinics/{clinic_id}` | Update clinic information |
| POST | `/clinics/{clinic_id}/working-hours` | Add or update working hours |
| GET | `/clinics/{clinic_id}/working-hours` | Retrieve working hours |

### Database Tables

- `clinics`: Stores clinic identifiers, names, locations, descriptions, active status, and creation timestamps.
- `clinic_working_hours`: Stores working hours and closed-day information for each clinic and weekday.

## 6. Database

PostgreSQL is used for persistent storage. Each service has its own database:

- `clinic_db` for the Clinic Service.
- `queue_db` for the Queue Service and Outbox Publisher.
- `notification_db` for the Notification Service API and Consumer.
- `field_clinic_test_db` for the Queue Service automated tests.

The `init-db/01-create-databases.sql` script runs on a fresh PostgreSQL volume and creates `queue_db`, `notification_db`, and `field_clinic_test_db`. The `clinic_db` database is created by the PostgreSQL container configuration.

The Queue Service uses the following main tables:

- `queue_bookings`: Stores patient bookings, clinic name, and turn information.
- `idempotency_records`: Stores idempotency keys and saved responses.
- `outbox_events`: Stores events waiting to be published or already published.

The Clinic Service uses the following tables:

- `clinics`: Stores clinic information.
- `clinic_working_hours`: Stores clinic working hours.

The Notification Service uses the following table:

- `notifications`: Stores notification details, clinic name, delivery channel, status, attempts, and timestamps. The `event_id` column is unique to prevent duplicate notifications.

The database uses transactions and unique constraints to maintain consistency.

### Database Migrations

Alembic migrations are provided for all three services:

- `clinic_service/alembic.ini` and `clinic_service/migrations/`
- `queue_service/alembic.ini` and `queue_service/migrations/`
- `notification_service/alembic.ini` and `notification_service/migrations/`

In Docker Compose, the one-time services `clinic_migrate`, `queue_migrate`, and `notification_migrate` run `alembic upgrade head` against their service databases before the application containers start. Each database contains an `alembic_version` table with the applied revision (`0001_initial`).

The services also keep table creation on startup as a safe fallback for standalone or test runs.

## 7. Asynchronous Communication

RabbitMQ is used for asynchronous event communication.

The Queue Service uses the Transactional Outbox Pattern.

When a booking is created, cancelled, or a patient is called, the corresponding event is stored in the database within the same transaction.

The Outbox Publisher reads pending events and publishes them to RabbitMQ.

The publisher uses the durable exchange `clinic.events` and the durable queue `clinic.notifications`.

Supported event types include:

- `booking_created`
- `booking_cancelled`
- `patient_called`

Publisher confirms and retry handling are used to improve message delivery reliability.

### Notification Service Processing

The Notification Service consumer reads messages from the durable queue `clinic.notifications`.

For each message, the consumer:

1. Validates the message format and event type.
2. Checks whether the event was already processed using the unique `event_id`.
3. Builds the notification message for the event type using the clinic name when available.
4. Stores the notification in the `notifications` table.
5. Delivers the notification through the configured channel. In Docker Compose, `NOTIFICATION_CHANNEL=email` sends a real email through Mailpit SMTP (`mailpit:1025`). A console/log channel remains available as a fallback.
6. Marks the notification as `sent` and records the delivery channel and timestamp.
7. Acknowledges the message.

If processing fails, the message is moved to the retry queue `clinic.notifications.retry`. After the retry delay expires, RabbitMQ returns it to the main queue. After three failed attempts, the message is moved to the dead-letter queue `clinic.notifications.dlq` and the notification status becomes `dead_lettered`.

Invalid messages are moved directly to the dead-letter queue.

### Notification API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | Check service availability |
| GET | `/notifications` | List notifications with optional filters |
| GET | `/notifications/{notification_id}` | Retrieve one notification |

Supported filters: `patient_id`, `clinic_id`, `status`, and `event_type`.

## 8. Running the Services

### Prerequisites

- Docker Desktop
- Docker Compose

### Start the Services

From the project root directory, run:

```bash
docker compose up --build -d
```

When upgrading an existing local deployment that still uses the old single-database layout, remove the old volume once with `docker compose down -v` before starting the updated stack.

### Check Running Containers

```bash
docker compose ps
```

The application services include healthchecks. The Queue Service waits for the Clinic Service to become healthy, and the application services wait for their Alembic migration jobs to complete successfully.

### Access the Queue Service API

Swagger documentation:

http://localhost:8001/docs

Queue Service:

http://localhost:8001/

### Access the Notification Service API

Swagger documentation:

http://localhost:8002/docs

Notification Service:

http://localhost:8002/

### Access the Clinic Service API

Swagger documentation:

http://localhost:8003/docs

Clinic Service:

http://localhost:8003/

### Access the Mailpit Inbox

Web interface:

http://localhost:8025

SMTP port: `1025`

Notification emails are addressed to `<patient_id>@fieldclinic.local` unless the `patient_id` is already an email address.

### Access RabbitMQ Management

http://localhost:15673

Use the RabbitMQ credentials configured in `compose.yaml`.

### Running a Second Copy of a Service

The application services are stateless and share the service databases. Because the application services do not use fixed `container_name` values, an extra Queue Service copy can be started on another host port while the main stack is running:

```bash
docker compose run --rm --no-deps -d -p 8011:8001 queue_service
```

The extra copy uses the same `queue_db`, Clinic Service, advisory locks, and idempotency records as the main instance. Stop it with `docker stop <container-name>` (or use `docker compose run` without `-d` in a separate terminal and press Ctrl+C). The `outbox_publisher` and `notification_consumer` can also be scaled because the publisher uses `FOR UPDATE SKIP LOCKED` and notifications have a unique `event_id`.

**Note:** The Docker Compose configuration runs the complete integrated system: PostgreSQL, RabbitMQ, Mailpit, Queue Service, Clinic Service, Outbox Publisher, Notification Service API, Notification Consumer, and the one-time migration services `clinic_migrate`, `queue_migrate`, and `notification_migrate`.

### Automated End-to-End Check

With the Docker Compose stack running, execute:

```bash
python scripts/e2e_check.py
```

The script checks service health, clinic management, working-hours validation, booking validation, idempotency, queue operations, asynchronous notification processing, clinic names in notifications, and real email delivery through Mailpit.

### Performance and Failure Experiment

With the Docker Compose stack running, execute:

```bash
python scripts/experiment.py --scenario all
```

The script runs four scenarios and writes `docs/experiment_results.json`:

- **normal**: 50 queue-read requests and 10 bookings under normal conditions.
- **latency**: 50 queue-read requests with 200 ms artificial latency (`QUEUE_LATENCY_SECONDS=0.2`).
- **clinic-down**: stops `clinic_service`, measures booking failures (HTTP 503) and queue reads, restarts the service, and retries the same idempotency keys.
- **consumer-down**: stops `notification_consumer`, creates bookings, confirms notifications are delayed, and measures delivery after restart.

## 9. Testing and Performance

### Automated Tests

The full automated test suite completed successfully:

| Test Suite | Passed Tests |
|---|---:|
| Queue Service | 26 |
| Clinic Service | 13 |
| Notification Service | 18 |
| **Total** | **57** |

**Overall result: 57 tests passed.**

The test run reported three warnings related to framework and test-client deprecations. They did not cause test failures.

The tests cover booking, cancellation, queue management, idempotency, concurrency, Outbox event creation, transient Clinic Service retry, clinic management, working hours validation, past-date rejection, clinic names in notifications, notification processing, email delivery, retries, dead-letter handling, the notification API, and OpenAPI response models.

### End-to-End Integration Testing

The complete system was tested using Docker Compose from a fresh volume. The verified workflow includes:

- Running Alembic migrations for all three service databases.
- Creating and updating clinics and working hours.
- Rejecting bookings for unknown clinics, inactive clinics, closed days, clinics without working hours, and past dates.
- Booking turns with idempotency and duplicate prevention.
- Viewing queues, cancelling bookings, and calling the next patient.
- Publishing events through the Outbox Publisher to RabbitMQ.
- Consuming events and storing notifications with clinic names.
- Delivering real notification emails to Mailpit and verifying them through the Mailpit API.
- Retrieving and filtering notifications through the Notification Service API.

The saved automated end-to-end script `scripts/e2e_check.py` completed successfully with all 46 checks passing.

### Performance Testing

The saved experiment script `scripts/experiment.py` measured queue reads and bookings under normal and failure conditions. Results from run `7D8975` on 2026-12-21 are stored in `docs/experiment_results.json`.

| Metric | Normal Queue Reads (50) | 200 ms Artificial Latency (50) |
|---|---:|---:|
| Successful Requests | 50 | 50 |
| Average Response Time | 14.26 ms | 215.08 ms |
| P50 | 12.84 ms | 211.79 ms |
| P95 | 24.53 ms | 226.30 ms |

Normal bookings (10 requests) averaged 66.96 ms with p50 52.69 ms and p95 133.20 ms.

When the Clinic Service was stopped, all 20 booking requests returned HTTP 503 with p50 3332.89 ms and p95 3403.34 ms, while queue reads stayed available (10/10 HTTP 200). After restarting the Clinic Service, the same 20 idempotency keys succeeded with HTTP 201, unique consecutive turn numbers, and no duplicate bookings. When the Notification Consumer was stopped, all 10 bookings succeeded (p50 71.76 ms, p95 114.99 ms); notifications were delayed and delivered by email after the consumer restarted.

### Failure Testing

The Outbox Publisher was tested while RabbitMQ was unavailable.

Pending events remained stored in PostgreSQL and were successfully published after RabbitMQ became available again.

The Notification Consumer was stopped while bookings were created. Messages remained in RabbitMQ and were processed after the consumer restarted.

The Clinic Service was stopped during booking requests. The Queue Service returned HTTP 503 after a bounded timeout/retry budget, queue reads continued to work, and bookings succeeded again with the same idempotency keys after the Clinic Service restarted.

Notification delivery failure was tested by simulating delivery failures. Messages moved through the retry queue and reached the dead-letter queue after three attempts.

### Multi-Instance Testing

Two Queue Service instances were tested against the same PostgreSQL database.

Concurrent booking requests received different turn numbers.

Cross-instance idempotency was also verified: repeating the same request through another instance returned the original booking instead of creating a duplicate.

## 10. Running Tests

From the project root directory, run:

```bash
pytest -q
```

The Queue Service tests require a PostgreSQL test database named `field_clinic_test_db` on `localhost:5432`. On a fresh Docker Compose volume, `init-db/01-create-databases.sql` creates this database automatically. For an existing volume created before this script was added, create it manually once:

```bash
docker compose exec db createdb -U clinic_user field_clinic_test_db
```

The Clinic Service and Notification Service tests use in-memory SQLite databases.

The current test suite covers the Queue Service, Clinic Service, Notification Service, and their integration behavior.

## 11. Project Structure

field-clinic-queues/
|-- clinic_service/
|   |-- main.py
|   |-- database.py
|   |-- models.py
|   |-- schemas.py
|   |-- alembic.ini
|   |-- migrations/
|   |-- Dockerfile
|-- notification_service/
|   |-- main.py
|   |-- schemas.py
|   |-- consumer.py
|   |-- service.py
|   |-- handlers.py
|   |-- delivery.py
|   |-- models.py
|   |-- database.py
|   |-- config.py
|   |-- alembic.ini
|   |-- migrations/
|   |-- Dockerfile
|   |-- README.md
|-- queue_service/
|   |-- main.py
|   |-- database.py
|   |-- models.py
|   |-- outbox_publisher.py
|   |-- alembic.ini
|   |-- migrations/
|   |-- Dockerfile
|-- init-db/
|   |-- 01-create-databases.sql
|-- scripts/
|   |-- e2e_check.py
|   |-- experiment.py
|-- tests/
|   |-- test_queue_service.py
|   |-- test_clinic_service.py
|   |-- test_notification_service.py
|-- docs/
|   |-- architecture.md
|   |-- architecture_diagram.png
|   |-- experiment_results.json
|   |-- final_report.md
|   |-- final_report.docx
|-- compose.yaml
|-- requirements.txt
|-- measure_queue_performance.py
|-- README.md

## 12. Team Responsibilities

The project was developed collaboratively.

- **Queue Service:** Responsible for patient queue management.
- **Clinic Service:** Responsible for clinic information and working hours.
- **Notification Service:** Responsible for processing asynchronous notification events.
- **All team members:** Integration, testing, documentation, and presentation.

## 13. Project Status

The Queue Service, Clinic Service, and Notification Service implementations are complete.

The Outbox Publisher, RabbitMQ communication, Notification Consumer, retry handling, and dead-letter handling have been tested.

All three services are integrated and running together using Docker Compose, with separate databases, Alembic migrations, healthchecks, working-hours enforcement, past-date validation, bounded Clinic Service retries, email notifications through Mailpit, and automated end-to-end and performance/failure experiment scripts.

The end-to-end workflow and failure scenarios have been verified.

The remaining submission task is recording the 3-5 minute demonstration video and preparing the 10-minute live presentation with a live failure demo.
