# Field Clinic Queue Management System

## Course Information

**Course:** نظم برمجية موزعة

**Instructor:** الدكتورة إسراء فراونة

**Students:**
- ربا عزمي عبد العزيز أبو بليمة
- رغد عزمي عبد العزيز أبو بليمة
- هديل السكني

**Submission Date:** To be completed

---

## 1. Introduction

The Field Clinic Queue Management System is a distributed system designed to manage patient queues in field clinics.

The system aims to organize patient turns, reduce waiting-time confusion, prevent duplicate bookings, and support reliable communication between services.

The project follows a microservices architecture in which each service is responsible for a specific part of the system.

## 2. Project Objectives

The main objectives are:

- Manage patient queue bookings.
- Assign unique turn numbers within each clinic and date.
- Prevent duplicate patient bookings.
- Support booking cancellation and calling the next patient.
- Provide reliable communication between distributed services.
- Handle failures and repeated requests safely.
- Measure service performance under normal and delayed conditions.

## 3. System Architecture

The planned system consists of three main services:

1. **Queue Service:** Manages patient bookings, cancellation, and turn calling.
2. **Clinic Service:** Manages clinic information.
3. **Notification Service:** Processes events and handles patient notifications.

The system uses PostgreSQL for persistent data storage and RabbitMQ for asynchronous event communication.

An Outbox Publisher is used to publish events stored in the database to RabbitMQ.

*The complete integration of all three services will be documented after implementation and verification.*

## 4. Queue Service Implementation

The Queue Service was implemented using Python, FastAPI, Pydantic, and SQLAlchemy.

Its main responsibilities include:

- Creating patient bookings.
- Retrieving clinic queues.
- Cancelling waiting bookings.
- Calling the next waiting patient.
- Assigning sequential turn numbers.
- Preventing duplicate bookings.

### 4.1 REST API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| POST | `/queues/book` | Create a patient booking |
| GET | `/queues/{clinic_id}` | Retrieve a clinic queue |
| DELETE | `/queues/bookings/{booking_id}` | Cancel a booking |
| POST | `/queues/{clinic_id}/call-next` | Call the next patient |
| GET | `/` | Service health check |

### 4.2 Idempotency

The booking endpoint requires an `Idempotency-Key` header.

The service stores the request hash and original response in the database.

If the same request is repeated with the same key, the service returns the previously stored response instead of creating another booking.

If the same key is reused with different request data, the service rejects the request.

### 4.3 Concurrency Control

The service uses PostgreSQL transactions and database constraints to protect booking operations.

Unique constraints prevent duplicate turn numbers for the same clinic and date and prevent the same patient from booking twice in the same clinic on the same date.

Database locking helps coordinate concurrent booking requests.

## 5. Asynchronous Communication

The system uses the Transactional Outbox Pattern.

When a booking is created, cancelled, or a patient is called, the corresponding event is stored in the database transaction.

The Outbox Publisher reads pending events and publishes them to RabbitMQ.

This approach helps prevent events from being lost when the message broker is temporarily unavailable.

The Notification Service consumer and complete end-to-end integration will be documented after verification.

## 6. Testing and Results

### 6.1 Automated Tests

The Queue Service automated test suite completed with:

- **16 tests passed**
- **1 warning**

The warning concerned a Starlette/httpx deprecation notice and did not cause test failure.

### 6.2 Performance Testing

Fifty GET requests were measured under two conditions.

| Metric | Normal Conditions | 200 ms Artificial Latency |
|---|---:|---:|
| Total Requests | 50 | 50 |
| Successful Requests | 50 | 50 |
| Average Response Time | 10.44 ms | 213.34 ms |
| P50 | 7.00 ms | 208.69 ms |
| P95 | 11.59 ms | 211.21 ms |

The results show that the Queue Service handled all 50 requests successfully in both conditions. Artificial latency increased response times as expected.

### 6.3 Multi-Instance Testing

Two Queue Service instances were tested using the same PostgreSQL database.

Concurrent booking requests received different turn numbers.

Cross-instance idempotency was also tested: repeating the same request through another instance returned the original booking instead of creating a duplicate.

### 6.4 Outbox and RabbitMQ Testing

The Outbox Publisher was tested with RabbitMQ.

Events were successfully published after the broker became available again.

The following event types were verified:

- `booking_created`
- `booking_cancelled`
- `patient_called`

Notification consumption remains to be verified.

## 7. Team Responsibilities

| Team Member / Role | Responsibility |
|---|---|
| رغد عزمي عبد العزيز أبو بليمة | Queue Service |
| ربا عزمي عبد العزيز أبو بليمة | Clinic Service |
| هديل السكني | Notification Service |
| All team members | Integration, testing, documentation, and presentation |

## 8. Remaining Work

The following work must be completed before final submission:

- Complete and verify the Clinic Service.
- Complete and verify the Notification Service consumer.
- Test communication between all three services.
- Verify the complete Docker Compose deployment.
- Perform an end-to-end scenario involving all services.
- Complete failure testing and document the results.
- Finalize the architecture diagram and API documentation.
- Record the project demonstration video.

## 9. Conclusion

The Queue Service provides the core functionality for managing patient queues in the Field Clinic Queue Management System.

The implementation demonstrates REST API development, persistent storage, idempotent operations, concurrency control, asynchronous event publishing, and performance testing.

The final system conclusions will be updated after the remaining services and full system integration have been completed.