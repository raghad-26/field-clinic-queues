# Field Clinic Queue Management System
## Project Report – Queue Service, Clinic Service, and Notification Service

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

This report documents the implementation and integration of the Queue Service, the Clinic Service, and the Notification Service, including the complete end-to-end workflow, database migrations, working-hours validation, email notifications, and failure testing.

## 2. Project Objectives

The main objectives are:

- Manage patient queue bookings.
- Manage clinic information and working hours.
- Assign unique turn numbers within each clinic and date.
- Prevent duplicate patient bookings.
- Support booking cancellation and calling the next patient.
- Validate clinic information before accepting new bookings.
- Enforce clinic working hours and reject closed-day or past-date bookings.
- Support reliable communication between distributed services.
- Handle repeated requests safely through idempotency.
- Support asynchronous event communication using RabbitMQ.
- Process events and deliver patient notifications reliably.
- Deliver real notification emails through SMTP and handle message failures and retries safely.
- Use separate databases and Alembic migrations for each service.
- Test service functionality, integration, and failure scenarios with an automated end-to-end script.

## 3. System Architecture

The system is designed using a microservices architecture.

Its components are:

1. **Queue Service:** Manages patient bookings, queue retrieval, cancellation, and calling the next patient.
2. **Clinic Service:** Manages clinic information, activation status, and working hours.
3. **Notification Service:** Consumes system events, stores notifications, delivers them, and exposes them through a REST API.
4. **PostgreSQL:** Provides persistent data storage using a separate database for each service.
5. **RabbitMQ:** Provides asynchronous message communication.
6. **Mailpit:** Provides a local SMTP server and web inbox for real email notification delivery.
7. **Outbox Publisher:** Publishes events stored in the database to RabbitMQ.
8. **Alembic Migrations:** Manage the database schema for each service before application startup.

### 3.1 Implemented Service Communication

The Queue Service communicates synchronously with the Clinic Service through HTTP requests.

Before creating a new booking, the Queue Service checks the requested clinic through the Clinic Service. It verifies that the clinic exists and is active. It then requests the clinic working hours and verifies that the requested weekday is open. For same-day bookings, the Queue Service also checks that the current time is inside the clinic working hours. Bookings with dates in the past are rejected before the Clinic Service is contacted.

The system also uses the Transactional Outbox Pattern and RabbitMQ for asynchronous event communication. The Outbox Publisher reads events from the database and publishes them to RabbitMQ. The Notification Consumer reads events from RabbitMQ, stores notifications in the database, delivers emails through Mailpit SMTP, and exposes notifications through the Notification Service API.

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
- Validating clinic working hours through the Clinic Service.
- Rejecting bookings on closed days, clinics without configured working hours, same-day bookings outside working hours, and past dates.
- Storing the clinic name with each booking and including it in event payloads.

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
2. It rejects the request with HTTP 400 if the booking date is in the past.
3. It checks whether the request is an idempotent replay.
4. For a new request, it sends an HTTP request to the Clinic Service.
5. The Clinic Service returns the clinic information.
6. The Queue Service checks the clinic's existence and active status.
7. The Queue Service requests the clinic working hours from the Clinic Service.
8. It checks that the requested weekday is configured as an open day and, for same-day bookings, that the current time is inside the working hours.
9. If the clinic is valid and active and the working hours allow the booking, the booking process continues.
10. If the clinic does not exist, the Queue Service returns HTTP 404.
11. If the clinic is inactive, the Queue Service returns HTTP 409.
12. If the clinic is closed on that day or currently outside working hours, the Queue Service returns HTTP 409.
13. If the Clinic Service cannot be reached, the Queue Service returns HTTP 503.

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
| Booking on a closed working day | HTTP 409 |
| Booking for a clinic without working hours | HTTP 409 |
| Booking with a date in the past | HTTP 400 |
| Independent turn numbering for the two clinics | Verified |
| Clinic name included in booking response and event payload | Verified |

The two clinics were also confirmed to maintain independent queue numbering.

### 6.3 Docker Compose Deployment

The project uses Docker Compose to run its main infrastructure and services.

The verified running components include:

- Queue Service.
- Clinic Service.
- Notification Service API.
- Notification Consumer.
- PostgreSQL database with separate databases per service.
- RabbitMQ.
- Mailpit SMTP server and web inbox.
- Outbox Publisher.
- One-time Alembic migration services (`clinic_migrate`, `queue_migrate`, `notification_migrate`).

The Queue Service and Clinic Service were rebuilt and run successfully. Communication between the two services was verified from inside the Queue Service container.

The Compose stack includes healthchecks for PostgreSQL, RabbitMQ, Mailpit, the Queue Service, the Clinic Service, and the Notification Service. The Queue Service waits for the Clinic Service healthcheck, and all application services wait for their migration job to complete successfully. The complete stack was verified from a fresh PostgreSQL volume.

## 7. Notification Service Implementation

The Notification Service was implemented using Python, FastAPI, Pydantic, SQLAlchemy, and pika.

The service consists of two components that use the same Docker image:

1. **Notification Service API:** A FastAPI service that exposes stored notifications on port `8002`.
2. **Notification Consumer:** A background process that consumes events from RabbitMQ, stores notifications, and delivers them through email or the console channel.

### 7.1 Main Features

- Consuming events from the durable RabbitMQ queue `clinic.notifications`.
- Processing the event types `booking_created`, `booking_cancelled`, and `patient_called`.
- Validating event messages and routing invalid messages to a dead-letter queue.
- Preventing duplicate notifications using the unique event identifier.
- Storing notification details, clinic name, delivery channel, and delivery status in PostgreSQL.
- Using the clinic name in notification messages when available, with fallback to the clinic identifier.
- Delivering notifications through email via SMTP (Mailpit in Docker Compose) with a console fallback channel.
- Retrying failed deliveries using a delayed retry queue.
- Moving messages to a dead-letter queue after repeated failures.
- Exposing notifications through a REST API with filtering support.

### 7.2 Event Processing Workflow

For each message received from RabbitMQ, the consumer:

1. Decodes and validates the JSON message.
2. Rejects unsupported event types and missing required fields.
3. Checks whether the `event_id` was already processed.
4. Builds the notification message based on the event type and clinic name.
5. Stores the notification in the `notifications` table.
6. Calls the configured delivery function.
7. Marks the notification as `sent` and records the delivery channel and timestamp.
8. Acknowledges the message after successful processing.

The `booking_created` payload uses `id` as the booking identifier, while `booking_cancelled` and `patient_called` use `booking_id`. Both formats are normalized into the `booking_id` column.

### 7.3 Notification Delivery and Retry Handling

Notification delivery uses a dedicated delivery function with two channels:

- **Email channel (`NOTIFICATION_CHANNEL=email`):** Sends a real email through SMTP using Python's `smtplib` and `EmailMessage`. In Docker Compose, the consumer sends emails to Mailpit (`mailpit:1025`), and the emails can be viewed in the Mailpit web interface at `http://localhost:8025`. Recipients are `<patient_id>@fieldclinic.local` unless the patient identifier is already an email address.
- **Console channel (`NOTIFICATION_CHANNEL=console`):** Writes the notification to the console and application logs.

The notification record is stored in PostgreSQL, and the delivery channel can be changed without changing the processing logic.

Notification statuses include:

- `pending`: The notification record was created.
- `sent`: Delivery completed successfully.
- `failed`: A delivery attempt failed and a retry was scheduled.
- `dead_lettered`: The message failed after the maximum number of attempts.

When processing fails, the consumer publishes the message to the retry queue `clinic.notifications.retry` with a retry counter. The retry queue uses a message TTL. After the TTL expires, RabbitMQ returns the message to the main queue.

After three failed attempts, the message is published to the dead-letter queue `clinic.notifications.dlq` and the notification status becomes `dead_lettered`.

Invalid messages, including malformed JSON, unsupported event types, and messages with missing required fields, are sent directly to the dead-letter queue.

The consumer also reconnects automatically with exponential backoff if the RabbitMQ connection is lost.

### 7.4 Notification API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | Service health check |
| GET | `/notifications` | List notifications with optional filters |
| GET | `/notifications/{notification_id}` | Retrieve one notification |

The list endpoint supports filtering by `patient_id`, `clinic_id`, `status`, and `event_type`.

### 7.5 Database Design

The Notification Service uses one main table in the dedicated `notification_db` database:

**notifications**
- Internal database ID.
- Unique event identifier.
- Event type.
- Booking identifier.
- Patient identifier.
- Clinic identifier.
- Clinic name.
- Booking date.
- Turn number.
- Delivery channel.
- Notification message.
- Delivery status.
- Attempts count.
- Last error.
- Creation timestamp.
- Delivery timestamp.

The unique constraint on `event_id` prevents duplicate notification records when the same event is delivered more than once.

## 8. Asynchronous Communication

The system uses the Transactional Outbox Pattern.

When a booking is created, cancelled, or a patient is called, the corresponding event is stored in the database transaction.

The Outbox Publisher reads pending events and publishes them to RabbitMQ.

The publisher uses the durable topic exchange `clinic.events` and the durable queue `clinic.notifications`.

Event payloads include the clinic name in addition to the clinic identifier, so notification messages can show the clinic name directly.

The Notification Consumer reads events from the queue, stores notifications in the `notifications` table, delivers emails through Mailpit, and acknowledges the messages.

This approach helps prevent events from being lost when the message broker is temporarily unavailable.

The following event types were verified end-to-end:

- `booking_created`
- `booking_cancelled`
- `patient_called`

The complete asynchronous workflow was verified: each queue operation created an Outbox event, the Outbox Publisher published it to RabbitMQ, the Notification Consumer stored the notification and delivered an email, and the Notification Service API returned the stored notification.

## 9. Testing and Results

### 9.1 Automated Tests

The current automated test suite completed successfully:

| Test Suite | Passed Tests |
|---|---:|
| Queue Service | 25 |
| Clinic Service | 13 |
| Notification Service | 17 |
| **Total** | **55** |

**Overall result: 55 tests passed.**

The test run reported three warnings related to framework and test-client deprecations. They did not cause test failures.

The Queue Service tests cover booking, cancellation, queue management, idempotency, concurrency, Outbox events, working-hours validation, closed days, missing working hours, same-day outside-hours rejection, past-date rejection, and clinic names.

The Notification Service tests cover event processing, idempotency, invalid messages, retry scheduling, dead-letter handling, email delivery, clinic-name messages, and the notification API.

### 9.2 Queue Service Performance Testing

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

### 9.3 Multi-Instance Testing

Two Queue Service instances were tested using the same PostgreSQL database.

Concurrent booking requests received different turn numbers.

Cross-instance idempotency was also tested. Repeating the same request through another instance returned the original booking instead of creating a duplicate.

### 9.4 Outbox and RabbitMQ Testing

The Outbox Publisher was tested with RabbitMQ.

Events were successfully published after the broker became available again.

The event types `booking_created`, `booking_cancelled`, and `patient_called` were verified.

Notification consumption was verified end-to-end. Events were consumed by the Notification Consumer, stored in PostgreSQL, delivered as emails to Mailpit, and returned by the Notification Service API.

The Notification Consumer was also stopped while bookings were created. Messages remained in RabbitMQ and were processed successfully after the consumer restarted.

### 9.5 End-to-End Integration Testing

The complete system was tested from a clean Docker Compose deployment with a fresh PostgreSQL volume. The verification covered:

- Applying Alembic migrations for `clinic_db`, `queue_db`, and `notification_db`.
- Automatic creation of the service databases and `field_clinic_test_db` by the database initialization script.
- Health checks for the Queue Service, Clinic Service, Notification Service, and Mailpit.
- Creating clinics, activating and deactivating clinics, and managing working hours.
- Rejecting bookings for unknown or inactive clinics.
- Rejecting bookings on closed days, for clinics without working hours, and for past dates.
- Rejecting bookings without an idempotency key.
- Booking turns with idempotency replay and duplicate patient protection.
- Independent turn numbering between clinics.
- Viewing queues, cancelling bookings, and calling the next patient.
- Publishing events through the Outbox Publisher to RabbitMQ.
- Consuming events and storing notifications with clinic names.
- Verifying notification event types, message content, delivery status, and email channel.
- Verifying real emails delivered to Mailpit, including recipients and subjects.
- Filtering notifications by patient, clinic, and event type.

The saved automated end-to-end script `scripts/e2e_check.py` completed successfully with all 46 checks passing.

### 9.6 Failure Testing

The following failure scenarios were tested:

| Scenario | Result |
|---|---|
| RabbitMQ unavailable during event publishing | Events remained pending and were published after RabbitMQ recovered |
| Notification Consumer stopped | Messages remained in RabbitMQ and were processed after restart |
| Clinic Service unavailable during booking | Queue Service returned HTTP 503; booking succeeded after Clinic Service restarted |
| Simulated notification delivery failure | Messages used the retry queue and reached the dead-letter queue after three attempts; notification status became `dead_lettered` |
| Invalid notification message | Message moved directly to the dead-letter queue |
| Email delivery failure | Delivery error triggers the same retry and dead-letter handling |

## 10. Team Responsibilities

| Team Member | Responsibility |
|---|---|
| Raghad Azmi Abdul Aziz Abu Buleima | Queue Service |
| Ruba Azmi Abdul Aziz Abu Buleima | Clinic Service |
| Hadeel Al-Sakani | Notification Service |
| All team members | System integration, testing, documentation, and presentation |

## 11. Remaining Work

The core implementation, integration, testing, and documentation are complete.

The following task remains before the final project submission:

- Record the final project demonstration video.

## 12. Conclusion

The Field Clinic Queue Management System demonstrates a microservices-based approach to managing patient queues in field clinics.

The Queue Service provides booking management, idempotency, concurrency control, working-hours validation, past-date rejection, and queue operations.

The Clinic Service independently manages clinic information and working hours.

The Notification Service consumes asynchronous events, stores notifications reliably, sends real emails through Mailpit SMTP, handles retries and failures, and exposes notifications through a REST API.

The integration between the three services enables the Queue Service to validate clinic availability and working hours before accepting new bookings and enables the Notification Service to process booking, cancellation, and patient-calling events asynchronously.

Each service uses its own PostgreSQL database managed by Alembic migrations, and the complete stack runs with healthchecks, deterministic startup ordering, and an automated end-to-end verification script.

The project demonstrates persistent storage using PostgreSQL, synchronous communication between services, asynchronous event publishing using the Transactional Outbox Pattern and RabbitMQ, consumer idempotency, retry handling, dead-letter handling, email notification delivery, database migrations, and complete end-to-end integration and failure testing.
