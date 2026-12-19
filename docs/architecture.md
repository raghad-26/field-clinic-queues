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
- Creating events using the Transactional Outbox Pattern.

### 3.2 Clinic Service

Responsible for:

- Managing clinic information.
- Providing clinic details.
- Managing clinic working hours.

### 3.3 Notification Service

Responsible for:

- Receiving events from RabbitMQ.
- Processing booking and cancellation notifications.
- Handling notification delivery failures and retries.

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

FastAPI provides the HTTP endpoints for the Queue Service.

### 5.2 Asynchronous Communication

RabbitMQ is used for asynchronous event communication.

The Queue Service does not publish messages directly during booking operations.

Instead, it follows the Transactional Outbox Pattern:

1. A booking, cancellation, or patient-calling operation updates the database.
2. The corresponding event is saved in the `outbox_events` table within the same database transaction.
3. The Outbox Publisher reads pending events.
4. The publisher sends events to the durable RabbitMQ exchange `clinic.events`.
5. Events are routed to the durable queue `clinic.notifications`.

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

The database provides transaction support and unique constraints to protect booking data.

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

## 8. Fault Tolerance and Reliability

The Queue Service and Outbox Publisher implement reliability mechanisms, including:

- Database transactions.
- Idempotent booking operations.
- PostgreSQL advisory locks.
- Database unique constraints.
- Transactional Outbox Pattern.
- RabbitMQ publisher confirms.
- Publishing retries with exponential backoff.
- Configurable artificial latency for performance testing.

The Outbox Publisher keeps failed events pending and retries publishing when RabbitMQ becomes available again.

Performance testing measures response times, including average latency, P50, and P95.

Further integration and failure-handling verification will be completed as the remaining services are integrated.

## 9. Deployment

Docker and Docker Compose are used to run the project's containerized components.

The current Compose configuration includes:

- PostgreSQL database.
- RabbitMQ message broker.
- Queue Service.
- Outbox Publisher.

The remaining services will be included in the integrated deployment configuration as their implementations are completed.

## 10. Architecture Summary

The architecture separates queue management, clinic management, and notification responsibilities into independent services.

The Queue Service manages booking operations and stores events transactionally.

The Outbox Publisher transfers those events to RabbitMQ, supporting asynchronous communication and reliable event publishing.

This design improves separation of responsibilities, data consistency, and fault tolerance.

## 11. Architecture Diagram

```mermaid
flowchart TD
    Client[Patient / Clinic Staff]

    subgraph Services[Microservices]
        Queue[Queue Service]
        Clinic[Clinic Service]
        Notification[Notification Service]
    end

    subgraph Infrastructure[Shared Infrastructure]
        DB[(PostgreSQL)]
        Outbox[Outbox Publisher]
        RabbitMQ[(RabbitMQ)]
    end

    Client -->|REST API| Queue
    Client -->|REST API| Clinic

    Queue -->|Store bookings and events| DB
    Clinic -->|Store clinic information| DB

    DB -->|Read pending events| Outbox
    Outbox -->|Publish events| RabbitMQ
    RabbitMQ -->|Consume events| Notification
```
