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
- Exposing stored notifications through a REST API.
- Handling message failures, retries, and dead-letter messages.

### Shared Infrastructure

- **PostgreSQL:** Persistent database storage.
- **RabbitMQ:** Asynchronous message communication.
- **Outbox Publisher:** Publishes events stored by the Queue Service to RabbitMQ.

## 3. Technologies Used

- Python
- FastAPI
- Pydantic
- SQLAlchemy
- PostgreSQL
- RabbitMQ
- Docker
- Docker Compose
- Pytest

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
- Validate clinic existence and active status through the Clinic Service.
- Create Outbox events for booking, cancellation, and patient-calling operations.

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

PostgreSQL is used for persistent storage.

The Queue Service uses the following main tables:

- `queue_bookings`: Stores patient bookings and turn information.
- `idempotency_records`: Stores idempotency keys and saved responses.
- `outbox_events`: Stores events waiting to be published or already published.

The Clinic Service uses the following tables:

- `clinics`: Stores clinic information.
- `clinic_working_hours`: Stores clinic working hours.

The Notification Service uses the following table:

- `notifications`: Stores notification details, delivery status, attempts, and timestamps. The `event_id` column is unique to prevent duplicate notifications.

The database uses transactions and unique constraints to maintain consistency.

The Clinic Service and Notification Service create their tables automatically at startup. In Docker Compose, the one-time `queue_db_init` service creates the Queue Service tables before the Queue Service and Outbox Publisher start.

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
3. Builds the notification message for the event type.
4. Stores the notification in the `notifications` table.
5. Simulates notification delivery through the console and logs, then marks the notification as `sent`.
6. Acknowledges the message.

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

### Check Running Containers

```bash
docker compose ps
```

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

### Access RabbitMQ Management

http://localhost:15673

Use the RabbitMQ credentials configured in `compose.yaml`.

**Note:** The Docker Compose configuration runs the complete integrated system: PostgreSQL, RabbitMQ, Queue Service, Clinic Service, Outbox Publisher, Notification Service API, Notification Consumer, and the one-time Queue database initialization service.

## 9. Testing and Performance

### Automated Tests

The full automated test suite completed successfully:

| Test Suite | Passed Tests |
|---|---:|
| Queue Service | 19 |
| Clinic Service | 13 |
| Notification Service | 12 |
| **Total** | **44** |

**Overall result: 44 tests passed.**

The test run reported three warnings related to framework and test-client deprecations. They did not cause test failures.

The tests cover booking, cancellation, queue management, idempotency, concurrency, Outbox event creation, clinic management, working hours, notification processing, retries, dead-letter handling, and the notification API.

### End-to-End Integration Testing

The complete system was tested using Docker Compose. The verified workflow includes:

- Creating and updating clinics and working hours.
- Rejecting bookings for unknown or inactive clinics.
- Booking turns with idempotency and duplicate prevention.
- Viewing queues, cancelling bookings, and calling the next patient.
- Publishing events through the Outbox Publisher to RabbitMQ.
- Consuming events and storing notifications.
- Retrieving and filtering notifications through the Notification Service API.

### Performance Testing

Fifty GET requests were measured under normal conditions and with artificial latency.

| Metric | Normal Conditions | 200 ms Artificial Latency |
|---|---:|---:|
| Total Requests | 50 | 50 |
| Successful Requests | 50 | 50 |
| Average Response Time | 10.44 ms | 213.34 ms |
| P50 | 7.00 ms | 208.69 ms |
| P95 | 11.59 ms | 211.21 ms |

All 50 requests succeeded in both test conditions.

### Failure Testing

The Outbox Publisher was tested while RabbitMQ was unavailable.

Pending events remained stored in PostgreSQL and were successfully published after RabbitMQ became available again.

The Notification Consumer was stopped while bookings were created. Messages remained in RabbitMQ and were processed after the consumer restarted.

The Clinic Service was stopped during a booking request. The Queue Service returned HTTP 503, and bookings succeeded again after the Clinic Service restarted.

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

The Queue Service tests require a PostgreSQL test database named `field_clinic_test_db` on `localhost:5432`. The Clinic Service and Notification Service tests use in-memory SQLite databases.

The current test suite covers the Queue Service, Clinic Service, Notification Service, and their integration behavior.

## 11. Project Structure

field-clinic-queues/
|-- clinic_service/
|   |-- main.py
|   |-- database.py
|   |-- models.py
|   |-- schemas.py
|   |-- Dockerfile
|-- notification_service/
|   |-- main.py
|   |-- consumer.py
|   |-- service.py
|   |-- handlers.py
|   |-- delivery.py
|   |-- models.py
|   |-- database.py
|   |-- config.py
|   |-- Dockerfile
|   |-- README.md
|-- queue_service/
|   |-- main.py
|   |-- database.py
|   |-- models.py
|   |-- outbox_publisher.py
|   |-- Dockerfile
|-- tests/
|   |-- test_queue_service.py
|   |-- test_clinic_service.py
|   |-- test_notification_service.py
|-- docs/
|   |-- architecture.md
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

All three services are integrated and running together using Docker Compose.

The end-to-end workflow and failure scenarios have been verified.

The remaining task is preparing the project demonstration video.
