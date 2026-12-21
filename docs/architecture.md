# Field Clinic Queue Management System

## 1. Project Overview

Field Clinic Queue Management System is a distributed application designed to organize patient queues in field clinics.

The system allows patients to book turns, view clinic queues, cancel bookings, and allows clinic staff to call the next waiting patient.

The main objective is to prevent duplicate turn numbers, maintain reliable booking records, and support communication between independent services.

## 2. Clinics

The system is designed to support two field clinics:

- Clinic A
- Clinic B

Each clinic has an independent daily queue and its own turn numbering sequence.

## 3. System Architecture

The project follows a Microservices Architecture.

The system is organized into the following components:

### 3.1 Queue Service

Responsible for:

- Booking patient turns.
- Viewing clinic queues.
- Cancelling waiting bookings.
- Calling the next waiting patient.
- Preventing duplicate patient bookings.
- Assigning unique turn numbers for each clinic and date.
- Handling concurrent booking requests.
- Supporting idempotent booking requests.
- Validating clinic availability through the Clinic Service.
- Validating clinic working hours through the Clinic Service.
- Rejecting bookings for closed days, clinics without working hours, same-day bookings outside working hours, and past dates.
- Storing the clinic name with each booking and including it in event payloads.
- Creating events using the Transactional Outbox Pattern.

### 3.2 Clinic Service

Responsible for:

- Creating and managing clinic information.
- Providing clinic details.
- Retrieving active and inactive clinics.
- Updating clinic information.
- Managing clinic working hours.
- Validating working-hour configurations.

### 3.3 Notification Service

Responsible for:

- Receiving events from RabbitMQ.
- Processing booking, cancellation, and patient-calling notifications.
- Preventing duplicate notifications using the unique event identifier.
- Storing notifications in PostgreSQL.
- Delivering notifications through email via SMTP (Mailpit in Docker Compose) or console fallback.
- Using clinic names in notification messages when available.
- Exposing stored notifications through a REST API.
- Handling notification delivery failures, retries, and dead-letter messages.

### 3.4 Outbox Publisher

The Outbox Publisher is a separate background process associated with the Queue Service.

It is responsible for:

- Reading pending events from the PostgreSQL Outbox table.
- Publishing events to RabbitMQ.
- Using publisher confirms.
- Retrying failed publishing attempts with exponential backoff.
- Marking successfully published events in the database.

## 4. Technologies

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

## 5. Communication Architecture

The system uses two communication approaches:

### 5.1 Synchronous Communication

REST APIs are used to receive client requests and perform service operations.

FastAPI provides HTTP endpoints for the Queue Service, the Clinic Service, and the Notification Service.

The Queue Service handles patient queue operations, while the Clinic Service provides endpoints for managing clinic information and working hours.

Before creating a new booking, the Queue Service sends an HTTP request to the Clinic Service to verify that the clinic exists and is active.

The Queue Service then requests the clinic working hours from the Clinic Service and verifies that the requested weekday is configured as an open day. For same-day bookings, it also verifies that the current time is inside the clinic working hours. Bookings for past dates are rejected before the Clinic Service is contacted.

Clinic Service calls use a 1-second timeout per attempt, up to 3 attempts with exponential backoff (0.1 s, then 0.2 s), and a 2-second total retry budget. Transport errors and HTTP 5xx responses are retried; HTTP 4xx responses are not. If validation still fails, the Queue Service returns HTTP 503 without creating a booking.

### 5.2 Asynchronous Communication

RabbitMQ is used for asynchronous event communication.

The Queue Service does not publish messages directly during booking operations.

Instead, it follows the Transactional Outbox Pattern:

1. A booking, cancellation, or patient-calling operation updates the database.
2. The corresponding event is saved in the `outbox_events` table within the same database transaction.
3. The Outbox Publisher reads pending events.
4. The publisher sends events to the durable RabbitMQ exchange `clinic.events`.
5. Events are routed to the durable queue `clinic.notifications`.
6. The Notification Consumer reads events from the queue, stores notifications, delivers them through the configured channel, and acknowledges the messages.

Supported event types include:

- `booking_created`
- `booking_cancelled`
- `patient_called`

## 6. Data Management

PostgreSQL is used for persistent data storage.

Each service uses a separate database:

- `clinic_db` for the Clinic Service.
- `queue_db` for the Queue Service and Outbox Publisher.
- `notification_db` for the Notification Service API and Consumer.
- `field_clinic_test_db` for the Queue Service automated tests.

The Queue Service uses the following tables in `queue_db`:

- `queue_bookings`: Stores patient bookings, clinic name, turn numbers, dates, and statuses.
- `idempotency_records`: Stores idempotency keys, request hashes, and saved responses.
- `outbox_events`: Stores events waiting to be published and their publishing status.

The Clinic Service uses the following tables in `clinic_db`:

- `clinics`: Stores clinic identifiers, names, locations, descriptions, active status, and creation timestamps.
- `clinic_working_hours`: Stores the working hours and closed-day information for each clinic.

The Notification Service uses the following table in `notification_db`:

- `notifications`: Stores event identifiers, clinic name, notification details, message content, delivery channel, delivery status, attempts, errors, and timestamps.

The services use SQLAlchemy to interact with their PostgreSQL databases.

The database provides persistent storage, transaction support, and constraints to protect data consistency.

### 6.1 Database Initialization and Migrations

The `init-db/01-create-databases.sql` script runs automatically on a fresh PostgreSQL volume and creates `queue_db`, `notification_db`, and `field_clinic_test_db`; `clinic_db` is created by the PostgreSQL container configuration.

Alembic manages the schema of each service database:

- `clinic_service/alembic.ini` and `clinic_service/migrations/`
- `queue_service/alembic.ini` and `queue_service/migrations/`
- `notification_service/alembic.ini` and `notification_service/migrations/`

In Docker Compose, the one-time services `clinic_migrate`, `queue_migrate`, and `notification_migrate` run `alembic upgrade head` against their respective databases. The application containers wait for their migration service to complete successfully before starting. Each database records the applied revision (`0001_initial`) in its `alembic_version` table.

The Clinic Service and Notification Service also keep table creation on startup as a safe fallback for standalone and test runs.

## 7. Consistency and Duplicate Prevention

Each clinic has an independent daily queue.

The Queue Service uses PostgreSQL transactions and advisory locks to coordinate concurrent booking requests. A transaction-scoped advisory lock on the idempotency key serialises concurrent retries, and a second advisory lock on `booking:{clinic_id}:{booking_date}` serialises turn allocation for the same clinic and date across all Queue Service instances. Cancellation and call-next use row-level `SELECT ... FOR UPDATE` locks.

Database unique constraints prevent:

- Assigning the same turn number twice in one clinic on the same date.
- Creating multiple bookings for the same patient in the same clinic on the same date.

### Idempotency

The booking endpoint requires an `Idempotency-Key` header.

The service stores the key, request hash, and original response.

When the same request is retried with the same key, the previously saved response is returned without creating another booking.

Reusing the same key with different booking data is rejected.

The Clinic Service also enforces unique clinic identifiers and unique working-hour entries for each clinic and weekday.

The Notification Service enforces a unique `event_id` for each stored notification. Repeated events are ignored, which makes the consumer safe for at-least-once message delivery.

## 8. Fault Tolerance and Reliability

The Queue Service, Outbox Publisher, and Notification Service implement reliability mechanisms, including:

- Database transactions.
- Idempotent booking operations.
- PostgreSQL advisory locks.
- Database unique constraints.
- Transactional Outbox Pattern.
- RabbitMQ publisher confirms.
- Publishing retries with exponential backoff.
- Consumer acknowledgement after successful processing.
- Consumer idempotency using the unique event identifier.
- Retry queue with a delivery delay.
- Dead-letter queue after repeated failures.
- Automatic consumer reconnection with backoff.
- Configurable artificial latency for performance testing.
- Docker Compose healthchecks for PostgreSQL, RabbitMQ, Mailpit, and all three FastAPI services.
- Explicit startup ordering using healthchecks and migration completion conditions.
- Alembic database migrations before application startup.

The Outbox Publisher keeps failed events pending and retries publishing when RabbitMQ becomes available again.

The Clinic Service uses database persistence and validation to maintain clinic information and working-hour consistency.

The Queue Service returns HTTP 503 if the Clinic Service cannot be reached during booking validation, and continues normally once the Clinic Service recovers.

The Notification Consumer moves failed messages to the retry queue `clinic.notifications.retry`. After the retry delay expires, messages return to the main queue. After three failed attempts, messages are moved to the dead-letter queue `clinic.notifications.dlq`. Invalid messages are moved directly to the dead-letter queue.

Performance and failure testing is automated in `scripts/experiment.py` and measures response times, including average latency, P50, and P95 under normal load, artificial latency, a stopped Clinic Service, and a stopped Notification Consumer. Results are stored in `docs/experiment_results.json` and summarized in `docs/final_report.md`.

The complete integrated system and its failure scenarios have been verified using Docker Compose from a fresh volume.

## 9. Deployment

Docker and Docker Compose are used to run the project's containerized components.

The Compose configuration includes:

- PostgreSQL database with initialization script and healthcheck.
- RabbitMQ message broker with a port-connectivity healthcheck.
- Mailpit SMTP server and web inbox.
- Queue Service.
- Clinic Service.
- Outbox Publisher.
- Notification Service API.
- Notification Consumer.
- One-time Alembic migration services (`clinic_migrate`, `queue_migrate`, `notification_migrate`).

The Clinic Service runs in a separate Docker container and exposes its API on host port `8003`, mapped to container port `8002`.

The Queue Service is exposed on host port `8001`.

The Notification Service API is exposed on host port `8002`.

The Notification Consumer uses the same Docker image as the Notification Service API and runs the consumer process.

The application services do not use fixed `container_name` values, so an additional stateless Queue Service copy can be started on another host port, for example `docker compose run --rm --no-deps -d -p 8011:8001 queue_service`, while sharing the same `queue_db` and PostgreSQL advisory locks. The `outbox_publisher` uses `FOR UPDATE SKIP LOCKED` and the Notification Consumer relies on the unique `event_id`, so both workers can also be scaled.

The Queue Service waits for the Clinic Service healthcheck to pass, and all application services wait for their migration job to complete successfully.

Mailpit exposes SMTP on host port `1025` and its web interface on host port `8025`. The Notification Consumer uses `NOTIFICATION_CHANNEL=email` with `SMTP_HOST=mailpit` and `SMTP_PORT=1025`.

The saved script `scripts/e2e_check.py` verifies the complete running system, including migrations, working-hours validation, asynchronous notifications, and email delivery through Mailpit.

## 10. Architecture Summary

The architecture separates queue management, clinic management, and notification responsibilities into independent services with separate databases.

The Queue Service manages patient booking operations, validates clinics and working hours through the Clinic Service, and stores events transactionally.

The Clinic Service manages clinic information and working hours through REST APIs.

The Outbox Publisher transfers pending events to RabbitMQ, supporting asynchronous communication and reliable event publishing.

The Notification Service consumes these events, stores notifications, delivers emails through Mailpit SMTP, and exposes notifications through a REST API.

Alembic migrations, healthchecks, and explicit startup ordering make deployments deterministic and repeatable.

This architecture improves separation of responsibilities, data consistency, maintainability, and fault tolerance.

## 11. Architecture Diagram

The rendered architecture diagram is saved as `docs/architecture_diagram.png` and embedded in the final report.

```mermaid
flowchart TD
    Client[Patient / Clinic Staff]

    subgraph Services[Microservices]
        Queue[Queue Service]
        Clinic[Clinic Service]
        Notification[Notification Service and Consumer]
    end

    subgraph Infrastructure[Shared Infrastructure]
        ClinicDB[(clinic_db)]
        QueueDB[(queue_db)]
        NotificationDB[(notification_db)]
        Outbox[Outbox Publisher]
        RabbitMQ[(RabbitMQ)]
        Mailpit[(Mailpit SMTP)]
        Migrations[Alembic Migrations]
    end

    Client -->|REST API| Queue
    Client -->|REST API| Clinic
    Client -->|REST API| Notification

    Queue -->|Validate clinic and working hours| Clinic
    Queue -->|Store bookings and events| QueueDB
    Clinic -->|Store clinic information and working hours| ClinicDB

    QueueDB -->|Read pending events| Outbox
    Outbox -->|Publish events| RabbitMQ
    RabbitMQ -->|Consume events| Notification
    Notification -->|Store notifications| NotificationDB
    Notification -->|Send email| Mailpit

    Migrations --> ClinicDB
    Migrations --> QueueDB
    Migrations --> NotificationDB
```
