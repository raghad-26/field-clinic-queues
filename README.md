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

The planned system consists of three main services:

### Queue Service

Responsible for:
- Booking patient turns.
- Viewing clinic queues.
- Cancelling waiting bookings.
- Calling the next waiting patient.
- Preventing duplicate bookings and turn numbers.
- Supporting safe concurrent booking requests.

### Clinic Service

Responsible for:
- Managing clinic information.
- Providing clinic details.
- Managing clinic working hours.

**Status:** Under development.

### Notification Service

Responsible for:
- Receiving events from RabbitMQ.
- Processing booking and cancellation notifications.
- Handling message failures and retries.

**Status:** Under development.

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

## 5. Database

PostgreSQL is used for persistent storage.

The Queue Service uses the following main tables:

- `queue_bookings`: Stores patient bookings and turn information.
- `idempotency_records`: Stores idempotency keys and saved responses.
- `outbox_events`: Stores events waiting to be published or already published.

The database uses transactions and unique constraints to maintain booking consistency.

## 6. Asynchronous Communication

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

The Notification Service consumer and its message-processing behavior are still under development and will be documented after implementation and testing.

## 7. Running the Available Services

### Prerequisites

- Docker Desktop
- Docker Compose

### Start the Available Services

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

### Access RabbitMQ Management

http://localhost:15673

Use the RabbitMQ credentials configured in `compose.yaml`.

**Note:** The current Docker Compose configuration runs the available infrastructure and Queue Service components. The complete three-service deployment will be documented after Clinic Service and Notification Service are implemented and integrated.

## 8. Testing and Performance

### Automated Tests

The Queue Service test suite completed successfully:

- 16 tests passed.
- 1 warning.

The warning was a deprecation notice and did not cause test failure.

The tests cover booking, cancellation, queue management, idempotency, concurrency, and Outbox event creation.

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

### Multi-Instance Testing

Two Queue Service instances were tested against the same PostgreSQL database.

Concurrent booking requests received different turn numbers.

Cross-instance idempotency was also verified: repeating the same request through another instance returned the original booking instead of creating a duplicate.

## 9. Running Tests

From the project root directory, run:

```bash
pytest -q
```

The current test suite covers the Queue Service implementation.

## 10. Project Structure

field-clinic-queues/
|-- clinic_service/
|-- notification_service/
|-- queue_service/
|   |-- main.py
|   |-- database.py
|   |-- models.py
|   |-- outbox_publisher.py
|   |-- Dockerfile
|-- tests/
|   |-- test_queue_service.py
|-- docs/
|   |-- architecture.md
|   |-- final_report.md
|   |-- final_report.docx
|-- compose.yaml
|-- requirements.txt
|-- measure_queue_performance.py
|-- README.md

## 11. Team Responsibilities

The project is being developed collaboratively.

- **Queue Service:** Responsible for patient queue management.
- **Clinic Service:** Responsible for clinic information and working hours.
- **Notification Service:** Responsible for processing asynchronous notification events.

The complete implementation and integration results will be added after all team members finish their assigned services.

## 12. Project Status

The Queue Service implementation and its main tests have been completed.

The Outbox Publisher and its communication with RabbitMQ have also been tested.

Clinic Service and Notification Service are still under development.

The remaining work includes:

- Completing the Clinic Service.
- Completing the Notification Service consumer.
- Integrating all three services.
- Testing the complete system using Docker Compose.
- Performing end-to-end and failure testing.
- Updating the final report and documentation.
- Preparing the project demonstration video.