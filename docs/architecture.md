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
- PostgreSQL
- RabbitMQ
- Docker
- Docker Compose
- Pytest

## 5. Communication Architecture

The system uses two communication approaches:

### 5.1 Synchronous Communication

REST APIs are used to receive client requests and perform service operations.

FastAPI provides HTTP endpoints for the Queue Service, the Clinic Service, and the Notification Service.

The Queue Service handles patient queue operations, while the Clinic Service provides endpoints for managing clinic information and working hours.

Before creating a new booking, the Queue Service sends an HTTP request to the Clinic Service to verify that the clinic exists and is active.

### 5.2 Asynchronous Communication

RabbitMQ is used for asynchronous event communication.

The Queue Service does not publish messages directly during booking operations.

Instead, it follows the Transactional Outbox Pattern:

1. A booking, cancellation, or patient-calling operation updates the database.
2. The corresponding event is saved in the `outbox_events` table within the same database transaction.
3. The Outbox Publisher reads pending events.
4. The publisher sends events to the durable RabbitMQ exchange `clinic.events`.
5. Events are routed to the durable queue `clinic.notifications`.
6. The Notification Consumer reads events from the queue, stores notifications, and acknowledges the messages.

Supported event types include:

- `booking_created`
- `booking_cancelled`
- `patient_called`

## 6. Data Management

PostgreSQL is used for persistent data storage.

The Queue Service uses the following tables:

- `queue_bookings`: Stores patient bookings, turn numbers, dates, and statuses.
- `idempotency_records`: Stores idempotency keys, request hashes, and saved responses.
- `outbox_events`: Stores events waiting to be published and their publishing status.

The Clinic Service uses the following tables:

- `clinics`: Stores clinic identifiers, names, locations, descriptions, active status, and creation timestamps.
- `clinic_working_hours`: Stores the working hours and closed-day information for each clinic.

The Notification Service uses the following table:

- `notifications`: Stores event identifiers, notification details, message content, delivery status, attempts, errors, and timestamps.

The services use SQLAlchemy to interact with the PostgreSQL database.

The database provides persistent storage, transaction support, and constraints to protect data consistency.

The Clinic Service and Notification Service create their tables automatically at startup. The Queue Service tables are created by the one-time `queue_db_init` service in Docker Compose before the Queue Service and Outbox Publisher start.

## 7. Consistency and Duplicate Prevention

Each clinic has an independent daily queue.

The Queue Service uses PostgreSQL transactions and advisory locks to coordinate concurrent booking requests.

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

The Outbox Publisher keeps failed events pending and retries publishing when RabbitMQ becomes available again.

The Clinic Service uses database persistence and validation to maintain clinic information and working-hour consistency.

The Notification Consumer moves failed messages to the retry queue `clinic.notifications.retry`. After the retry delay expires, messages return to the main queue. After three failed attempts, messages are moved to the dead-letter queue `clinic.notifications.dlq`. Invalid messages are moved directly to the dead-letter queue.

Performance testing measures response times, including average latency, P50, and P95.

The complete integrated system and its failure scenarios have been verified using Docker Compose.

## 9. Deployment

Docker and Docker Compose are used to run the project's containerized components.

The Compose configuration includes:

- PostgreSQL database.
- RabbitMQ message broker.
- Queue Service.
- Clinic Service.
- Outbox Publisher.
- Notification Service API.
- Notification Consumer.
- One-time Queue database initialization service (`queue_db_init`).

The Clinic Service runs in a separate Docker container and exposes its API on host port `8003`, mapped to container port `8002`.

The Queue Service is exposed on host port `8001`.

The Notification Service API is exposed on host port `8002`.

The Notification Consumer uses the same Docker image as the Notification Service API and runs the consumer process.

The `queue_db_init` service uses the Queue Service image, creates the Queue Service tables, and exits successfully before the Queue Service and Outbox Publisher start.

## 10. Architecture Summary

The architecture separates queue management, clinic management, and notification responsibilities into independent services.

The Queue Service manages patient booking operations, validates clinics through the Clinic Service, and stores events transactionally.

The Clinic Service manages clinic information and working hours through REST APIs.

The Outbox Publisher transfers pending events to RabbitMQ, supporting asynchronous communication and reliable event publishing.

The Notification Service consumes these events, stores notifications, and exposes them through a REST API.

This architecture improves separation of responsibilities, data consistency, maintainability, and fault tolerance.

## 11. Architecture Diagram

```mermaid
flowchart TD
    Client[Patient / Clinic Staff]

    subgraph Services[Microservices]
        Queue[Queue Service]
        Clinic[Clinic Service]
        Notification[Notification Service and Consumer]
    end

    subgraph Infrastructure[Shared Infrastructure]
        DB[(PostgreSQL)]
        Outbox[Outbox Publisher]
        RabbitMQ[(RabbitMQ)]
    end

    Client -->|REST API| Queue
    Client -->|REST API| Clinic
    Client -->|REST API| Notification

    Queue -->|Validate clinic| Clinic
    Queue -->|Store bookings and events| DB
    Clinic -->|Store clinic information and working hours| DB

    DB -->|Read pending events| Outbox
    Outbox -->|Publish events| RabbitMQ
    RabbitMQ -->|Consume events| Notification
    Notification -->|Store notifications| DB
```
