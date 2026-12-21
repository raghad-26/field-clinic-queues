# Field Clinic Queue Management System
## Project Report – Queue Service and Clinic Service

## Course Information

**Course:** Distributed Software Systems

**Instructor:** Dr. Israa Farawneh

**Students:**
- Raghad Azmi Abdul Aziz Abu Buleima
- Ruba Azmi Abdul Aziz Abu Buleima
- Hadeel Al-Sakani

**Submission Date:** December 20, 2026

---

## 1. Introduction

The Field Clinic Queue Management System is a distributed application designed to organize patient queues in field clinics.

The system aims to simplify patient booking, reduce waiting-time confusion, prevent duplicate bookings, and support reliable communication between independent services.

The project follows a microservices architecture. Each service is responsible for a specific part of the system and communicates with other services through defined interfaces and asynchronous events.

This report documents the implementation and integration of the Queue Service and Clinic Service. The Notification Service will be documented and integrated into this report after its implementation is completed.

## 2. Project Objectives

The main objectives are:

- Manage patient queue bookings.
- Manage clinic information and working hours.
- Assign unique turn numbers within each clinic and date.
- Prevent duplicate patient bookings.
- Support booking cancellation and calling the next patient.
- Validate clinic information before accepting new bookings.
- Support reliable communication between distributed services.
- Handle repeated requests safely through idempotency.
- Support asynchronous event communication using RabbitMQ.
- Test service functionality and integration.

## 3. System Architecture

The system is designed using a microservices architecture.

Its planned components are:

1. **Queue Service:** Manages patient bookings, queue retrieval, cancellation, and calling the next patient.
2. **Clinic Service:** Manages clinic information, activation status, and working hours.
3. **Notification Service:** Will consume system events and handle patient notifications.
4. **PostgreSQL:** Provides persistent data storage.
5. **RabbitMQ:** Provides asynchronous message communication.
6. **Outbox Publisher:** Publishes events stored in the database to RabbitMQ.

### 3.1 Implemented Service Communication

The Queue Service communicates synchronously with the Clinic Service through HTTP requests.

Before creating a new booking, the Queue Service checks the requested clinic through the Clinic Service. It verifies that the clinic exists and is active.

The system also uses the Transactional Outbox Pattern and RabbitMQ for asynchronous event publishing.

The Notification Service consumer and complete three-service integration remain pending.

## 4. Queue Service Implementation

The Queue Service was implemented using Python, FastAPI, Pydantic, and SQLAlchemy.

Its main responsibilities include:

- Creating patient bookings.
- Retrieving clinic queues.
- Cancelling waiting bookings.
- Calling the next waiting patient.
- Assigning sequential turn numbers.
- Preventing duplicate bookings.
- Validating clinic availability through the Clinic Service.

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

The service stores the request information and original response in the database.

When the same request is repeated with the same key, the service returns the previously stored response instead of creating another booking.

Reusing the same key with different request data is rejected.

This mechanism protects the system against duplicate bookings caused by repeated requests.

### 4.3 Concurrency Control

The Queue Service uses PostgreSQL transactions and database constraints to protect booking operations.

Unique constraints prevent duplicate turn numbers for the same clinic and date and prevent the same patient from booking twice in the same clinic on the same date.

Database locking helps coordinate concurrent booking requests.

## 5. Clinic Service Implementation

The Clinic Service was implemented using Python, FastAPI, Pydantic, and SQLAlchemy.

It is responsible for managing clinic information independently from the Queue Service.

Its main features include:

- Creating new clinics.
- Listing registered clinics.
- Retrieving clinic details.
- Updating clinic information.
- Activating and deactivating clinics.
- Adding and updating clinic working hours.
- Retrieving clinic working hours.

### 5.1 REST API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | Service health check |
| POST | `/clinics` | Create a clinic |
| GET | `/clinics` | List clinics |
| GET | `/clinics/{clinic_id}` | Retrieve clinic details |
| PATCH | `/clinics/{clinic_id}` | Update clinic information |
| POST | `/clinics/{clinic_id}/working-hours` | Add or update working hours |
| GET | `/clinics/{clinic_id}/working-hours` | Retrieve working hours |

### 5.2 Database Design

The Clinic Service uses two main database models:

**Clinic**
- Internal database ID.
- Unique clinic identifier.
- Clinic name.
- Location.
- Description.
- Active status.
- Creation timestamp.

**ClinicWorkingHours**
- Clinic reference.
- Weekday.
- Opening time.
- Closing time.
- Closed-day status.

A clinic can have multiple working-hours records. The relationship uses a foreign key and a uniqueness constraint for each clinic and weekday.

### 5.3 Registered Clinics

Two clinics were created and verified:

| Clinic ID | Clinic Name | Location | Status |
|---|---|---|---|
| CLINIC001 | Central Health Clinic - Updated | Main Area - Updated | Active |
| CLINIC002 | Community Health Clinic | Secondary Area | Active |

Working hours were also registered and retrieved successfully for both clinics.

## 6. Queue Service and Clinic Service Integration

The two implemented services were integrated and tested using Docker Compose.

The Queue Service communicates with the Clinic Service using the internal Docker network.

The Clinic Service URL is configured through the `CLINIC_SERVICE_URL` environment variable.

### 6.1 Clinic Validation Workflow

When a patient submits a new booking:

1. The Queue Service receives the booking request.
2. It checks whether the request is an idempotent replay.
3. For a new request, it sends an HTTP request to the Clinic Service.
4. The Clinic Service returns the clinic information.
5. The Queue Service checks the clinic's existence and active status.
6. If the clinic is valid and active, the booking process continues.
7. If the clinic does not exist, the Queue Service returns HTTP 404.
8. If the clinic is inactive, the Queue Service returns HTTP 409.
9. If the Clinic Service cannot be reached, the Queue Service returns HTTP 503.

Previously stored idempotent responses can be replayed without repeating the clinic validation request.

### 6.2 Integration Verification

The following integration scenarios were verified:

| Scenario | Result |
|---|---|
| Queue Service successfully contacts Clinic Service | HTTP 200 |
| Booking for CLINIC001 | HTTP 201 |
| Repeating the same booking with the same idempotency key | Original booking returned; no duplicate created |
| Booking for an unknown clinic | HTTP 404 |
| Booking for CLINIC002 | HTTP 201 |
| Independent turn numbering for the two clinics | Verified |

The two clinics were also confirmed to maintain independent queue numbering.

### 6.3 Docker Compose Deployment

The project uses Docker Compose to run its main infrastructure and services.

The verified running components include:

- Queue Service.
- Clinic Service.
- PostgreSQL database.
- RabbitMQ.
- Outbox Publisher.

The Queue Service and Clinic Service were rebuilt and run successfully. Communication between the two services was verified from inside the Queue Service container.

## 7. Asynchronous Communication

The system uses the Transactional Outbox Pattern.

When a booking is created, cancelled, or a patient is called, the corresponding event is stored in the database transaction.

The Outbox Publisher reads pending events and publishes them to RabbitMQ.

This approach helps prevent events from being lost when the message broker is temporarily unavailable.

The following event types were verified:

- `booking_created`
- `booking_cancelled`
- `patient_called`

The Notification Service consumer and end-to-end notification delivery will be documented after implementation and testing.

## 8. Testing and Results

### 8.1 Automated Tests

The current automated test suite completed successfully:

| Test Suite | Passed Tests |
|---|---:|
| Queue Service | 19 |
| Clinic Service | 13 |
| **Total** | **32** |

**Overall result: 32 tests passed.**

The test run reported three warnings related to framework and test-client deprecations. They did not cause test failures.

### 8.2 Queue Service Performance Testing

The following previously recorded Queue Service performance results are included:

| Metric | Normal Conditions | 200 ms Artificial Latency |
|---|---:|---:|
| Total Requests | 50 | 50 |
| Successful Requests | 50 | 50 |
| Average Response Time | 10.44 ms | 213.34 ms |
| P50 | 7.00 ms | 208.69 ms |
| P95 | 11.59 ms | 211.21 ms |

All 50 requests succeeded in both conditions. Artificial latency increased response times as expected.

These measurements describe the Queue Service performance test, not a performance benchmark of the complete integrated system.

### 8.3 Multi-Instance Testing

Two Queue Service instances were tested using the same PostgreSQL database.

Concurrent booking requests received different turn numbers.

Cross-instance idempotency was also tested. Repeating the same request through another instance returned the original booking instead of creating a duplicate.

### 8.4 Outbox and RabbitMQ Testing

The Outbox Publisher was tested with RabbitMQ.

Events were successfully published after the broker became available again.

The event types `booking_created`, `booking_cancelled`, and `patient_called` were verified.

Notification consumption remains pending.

## 9. Team Responsibilities

| Team Member | Responsibility |
|---|---|
| Raghad Azmi Abdul Aziz Abu Buleima | Queue Service |
| Ruba Azmi Abdul Aziz Abu Buleima | Clinic Service |
| Hadeel Al-Sakani | Notification Service |
| All team members | System integration, testing, documentation, and presentation |

## 10. Remaining Work

The following tasks remain before the final project submission:

- Complete the Notification Service implementation.
- Integrate the Notification Service with RabbitMQ.
- Verify that notifications are processed from published events.
- Test the complete workflow across all three services.
- Perform final end-to-end and failure testing.
- Update the architecture diagram and API documentation.
- Add Notification Service test results.
- Record the final project demonstration.

The Queue Service, Clinic Service, and their direct integration have already been implemented and verified.

## 11. Conclusion

The Field Clinic Queue Management System demonstrates a microservices-based approach to managing patient queues in field clinics.

The Queue Service provides booking management, idempotency, concurrency control, and queue operations.

The Clinic Service independently manages clinic information and working hours.

The integration between these two services enables the Queue Service to validate clinic information before accepting new bookings.

The project also demonstrates persistent storage using PostgreSQL and asynchronous event publishing using the Transactional Outbox Pattern and RabbitMQ.

The final report will be extended after the Notification Service is implemented and the complete three-service system is integrated and tested.
