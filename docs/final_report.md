# Field Clinic Queue Management System

## Final Project Report

**Course:** Distributed Software Systems (BSWE4321)

**Instructor:** Dr. Israa Farawneh

**Students:**
- Raghad Azmi Abdul Aziz Abu Buleima
- Ruba Azmi Abdul Aziz Abu Buleima
- Hadeel Al-Sakani

**Submission Date:** December 21, 2026

**Project Repository:** https://github.com/raghad-26/field-clinic-queues

**Abstract:** This report presents the design, implementation, and evaluation of a distributed system that manages patient queues in field clinics. The prototype consists of three FastAPI services (Queue Service, Clinic Service, and Notification Service) that run in Docker containers, use a separate PostgreSQL database per service, validate clinic availability and working hours synchronously, and exchange booking events asynchronously through a RabbitMQ broker using the Transactional Outbox Pattern. The system prevents duplicate bookings and duplicate turn numbers under concurrent requests using PostgreSQL transactions, advisory locks, unique constraints, and idempotency keys. Fault-tolerance mechanisms include timeouts, bounded retries with exponential backoff, publisher confirms, consumer idempotency, retry queues, dead-letter queues, and healthchecked startup ordering. The report includes automated test results, end-to-end verification, and measured p50/p95 latency under normal conditions, artificial latency, a stopped Clinic Service, and a stopped Notification Consumer.

<!-- pagebreak -->

## 1. The Problem and the Requirements

### 1.1 Problem Statement

Field clinics often serve a large number of patients with limited staff, limited network connectivity, and frequent interruptions in electricity or Internet access. When patients book turns at several clinics, the same turn number may be assigned to two patients, a patient may book twice by mistake, or staff may accept a booking for a clinic that is closed or inactive. Centralising this information in one place helps, but a single application and a single database become a bottleneck and a single point of failure when clinics are in different locations and the network is unreliable.

The Field Clinic Queue Management System addresses the following problem: patients need to book a turn at one of several clinics, view the current queue, and receive a notification when their booking changes; clinic staff need to call the next waiting patient and cancel bookings; and clinic administrators need to keep clinic information and working hours up to date. The system must guarantee that no turn number is given to two patients in the same clinic on the same day, that duplicate patient bookings are rejected, and that notification failures do not block or lose a booking. The problem was chosen from the field-clinic-queues option in the course project brief [1], because it naturally requires several services, a real consistency decision, and a failure mode that can be demonstrated live.

### 1.2 Users and Stakeholders

| User / Actor | Interaction with the system | Main needs |
|---|---|---|
| Patient | Calls the Queue Service to book, view the queue, or cancel a booking; reads or receives notifications | A correct turn number, no duplicate booking, a clear queue position, and timely notification |
| Clinic staff | Views a clinic queue and calls the next waiting patient through the Queue Service | Correct ordering, safe concurrent calls, and visibility of cancelled or called bookings |
| Clinic administrator | Creates clinics, updates names and locations, activates or deactivates clinics, and configures weekly working hours through the Clinic Service | Accurate clinic configuration and rejection of invalid working hours |
| Notification Service (system actor) | Consumes booking, cancellation, and patient-called events from RabbitMQ, stores notifications, and sends email | At-least-once event delivery, duplicate suppression, and retry/dead-letter handling |
| System operator | Runs `docker compose up`, checks health, inspects RabbitMQ and Mailpit, and reads logs | Predictable startup, observable failures, and easy recovery |
| Evaluator / instructor | Uses `/docs` and the end-to-end script to verify the prototype, including a failure scenario | Reproducible scenario and measurable behaviour under failure |

All patient identifiers, clinic names, and email addresses used in the prototype are synthetic. No real patient data is collected or stored, which respects the privacy rule in the project brief [1].

### 1.3 Expected Load and Assumptions

No real clinic statistics were provided to the team, so the following figures are explicit planning assumptions rather than measured field data. They are based on the scale of a small network of community field clinics and on the capacity of a single PostgreSQL instance and a single RabbitMQ node. The assumptions are deliberately modest; the architecture is designed so that service replicas can be added without changing the data model.

| Parameter | Assumption | Basis / source |
|---|---|---|
| Number of clinics in the prototype | 2 configured clinics (Clinic A and Clinic B) | Course brief describes "several clinics"; the prototype demonstrates two independent daily queues [1] |
| Target deployment size | 10 to 20 clinics | Planning assumption for a small field-clinic network; no field statistics were available |
| Patients per clinic per day | 150 to 400 | Planning assumption for a busy small clinic; not measured |
| Peak booking rate | About 10 to 20 requests per minute per clinic, with bursts of 5 to 10 concurrent booking attempts in the morning | Planning assumption derived from 300 patients arriving mostly in a 3 to 4 hour morning window |
| Read/write ratio | Roughly 5 queue reads for every booking write | Planning assumption; queue screens and staff refresh frequently |
| Notification volume | One notification per booking, cancellation, or patient-called event, so at most about 3 to 5 notifications per booking lifecycle | Derived from the implemented event types |
| Availability target | 99% monthly availability for the prototype's single-host deployment; writes may fail fast when the Clinic Service is unavailable, while queue reads continue | Course requirement for availability and fault tolerance; realistic target for a single Docker host [1] |
| Response-time target | p95 below 300 ms for queue reads under normal load; p95 below 1 s for successful bookings; failure responses bounded to a few seconds | Derived from the measured baseline in Section 8 and typical interactive use |
| Consistency target | Strong consistency for turn assignment and duplicate prevention inside `queue_db`; eventual consistency for notifications | Required to satisfy "no turn may be given to two patients" [1] |
| Data retention | Prototype stores data for the lifetime of the Docker volume; no archival or backup policy yet | Prototype scope |

### 1.4 Functional Requirements

| ID | Requirement | Priority |
|---|---|---|
| FR-01 | A patient can book a turn for a clinic and date; the system assigns a unique sequential turn number per clinic and date. | Must |
| FR-02 | The booking endpoint requires an `Idempotency-Key` header and returns the original booking when the same request is retried with the same key and data. | Must |
| FR-03 | Reusing an idempotency key with different booking data is rejected. | Must |
| FR-04 | The same patient cannot hold two bookings in the same clinic on the same date. | Must |
| FR-05 | A patient or staff member can retrieve the queue of a clinic for a date, ordered by turn number. | Must |
| FR-06 | A waiting booking can be cancelled; a cancelled or already-called booking cannot be cancelled again. | Must |
| FR-07 | Clinic staff can call the next waiting patient of a clinic and date; the booking moves to the `called` state. | Must |
| FR-08 | Before accepting a booking, the Queue Service verifies with the Clinic Service that the clinic exists, is active, and is open on the requested weekday; same-day bookings must also fall inside the working hours. | Must |
| FR-09 | Bookings on past dates are rejected; bookings for clinics without working hours are rejected. | Must |
| FR-10 | The Clinic Service manages clinics (create, list, read, update, activate/deactivate) and weekly working hours. | Must |
| FR-11 | Each booking, cancellation, and patient-called operation creates an event that is published asynchronously through RabbitMQ and consumed by the Notification Service. | Must |
| FR-12 | The Notification Service stores one notification per event, includes the clinic name when available, and delivers notifications by email through SMTP (Mailpit in the prototype) or console. | Must |
| FR-13 | Failed notification deliveries are retried with a delay and moved to a dead-letter queue after the configured number of attempts; invalid messages go directly to the dead-letter queue. | Must |
| FR-14 | The Notification Service exposes stored notifications through a REST API with filters by patient, clinic, status, and event type. | Must |
| FR-15 | All services expose interactive OpenAPI documentation at `/docs` and Pydantic request/response models. | Must |

### 1.5 Non-Functional Requirements

| ID | Category | Requirement | How it is addressed |
|---|---|---|---|
| NFR-01 | Availability | Queue reads should remain available when the Clinic Service or Notification Consumer is down; the system should recover automatically after a container restart. | The read path uses only `queue_db`; Docker Compose restarts application containers; RabbitMQ queues are durable; the Outbox Pattern decouples writes from notification delivery. |
| NFR-02 | Response time | p95 queue read latency should stay below 300 ms under normal conditions and below 500 ms with 200 ms injected downstream latency; failed bookings should return within a few seconds rather than hanging. | Measured baseline is 24.53 ms p95 (Section 8); the Clinic Service call has a 1 s per-attempt timeout, up to 3 attempts, and a 2 s total retry budget. |
| NFR-03 | Consistency | No two patients may receive the same turn number in a clinic on a date; no duplicate patient booking or duplicate notification for one event may be created, even with concurrent replicas and retries. | PostgreSQL transactions, transaction-scoped advisory locks, unique constraints, idempotency records, and a unique `event_id` on notifications. |
| NFR-04 | Fault tolerance | A lost reply must not cause a duplicate booking; broker or email outages must not lose events or bookings. | Idempotent booking writes, Transactional Outbox, publisher confirms, durable queues, retry queue with TTL, dead-letter queue, and bounded retries with backoff. |
| NFR-05 | Scalability | Application services must be stateless so that more than one copy can run against the same data store. | All session state is stored in PostgreSQL or RabbitMQ; configuration is passed through environment variables; the Queue Service was tested with two instances. |
| NFR-06 | Maintainability | Each service should own one responsibility, have its own schema, and be independently deployable. | Microservices with database-per-service, Alembic migrations per service, and clear module boundaries. |
| NFR-07 | Portability | The complete system must start with one `docker compose up` command. | Dockerfiles for each service, `compose.yaml`, healthchecks, and one-shot migration jobs. |
| NFR-08 | Privacy and security | Only synthetic data is used; no real patient data is collected. | Synthetic IDs such as `PAT001`, local Mailpit inbox, and documented test data. Authentication and TLS are outside the prototype scope (see Section 9). |
| NFR-09 | Observability | Health endpoints, logs, RabbitMQ management UI, Mailpit inbox, and an automated end-to-end script should make failures visible. | `/` health endpoints on all APIs, Docker healthchecks, RabbitMQ UI on port 15673, Mailpit UI on port 8025, and `scripts/e2e_check.py`. |

### 1.6 Scope and Assumptions

The prototype covers the complete main scenario from booking to notification and one controlled failure scenario. It does not include a graphical patient app, authentication, payment, real SMS gateways, or offline synchronisation on patient devices. The system assumes that all containers share a Docker network, that the PostgreSQL volume is persistent, and that the Clinic Service is the authoritative source of clinic information. When the Clinic Service is unreachable, the Queue Service deliberately fails new bookings with HTTP 503 instead of accepting a booking that might violate the current clinic configuration; this consistency-over-availability choice is discussed in Section 6.

## 2. Architecture

### 2.1 Architecture Diagram

![Figure 1: System architecture showing synchronous REST validation, asynchronous RabbitMQ events, separate PostgreSQL databases, and container deployment.](architecture_diagram.png)

The diagram shows the three independently deployable FastAPI services, the two background workers (Outbox Publisher and Notification Consumer), RabbitMQ, the three service databases, and Mailpit. Blue arrows are synchronous REST calls, green arrows are asynchronous event or email flows, and brown/grey arrows are database accesses.

### 2.2 Chosen Styles and System Architecture

The system combines three complementary architectural styles:

1. **Microservices architecture.** The system is split into a Queue Service, a Clinic Service, and a Notification Service. Each service has a single primary responsibility, its own code package, its own Docker image build, and its own PostgreSQL database (`queue_db`, `clinic_db`, and `notification_db`). This style was chosen because queue booking, clinic configuration, and notification delivery have different consistency needs, different failure modes, and different scaling profiles. A failure in email delivery or in the Clinic Service should not take down the queue read path, and each service can be developed and tested independently [2], [5].

2. **Event-driven architecture with publish/subscribe messaging.** State changes in the Queue Service are written to an outbox table in the same database transaction and later published to RabbitMQ. The Notification Service consumes events from a durable queue. This decouples the booking response time from email delivery and makes notifications resilient to consumer downtime [4], [11].

3. **Layered REST architecture inside each service.** Each FastAPI service is organised into an API layer (routes, status codes, Pydantic schemas), a domain/service layer (validation, idempotency, event creation, notification processing), and a persistence layer (SQLAlchemy models and Alembic migrations). Clients interact with the services through REST/JSON APIs documented automatically at `/docs` [6], [7].

At the system level, the architecture is a **database-per-service microservices system with synchronous query/validation calls and asynchronous choreographed events**. The Queue Service owns bookings, turn numbers, idempotency records, and outbox events. The Clinic Service owns clinic profiles and working hours. The Notification Service owns stored notifications and delivery state. PostgreSQL is the shared data store infrastructure, but each service has a separate logical database, so no service reads or writes another service's tables directly.

### 2.3 Component Responsibilities

| Component | Responsibility | Communication |
|---|---|---|
| Queue Service (`queue_service`, port 8001) | Booking, queue retrieval, cancellation, calling the next patient, idempotency, duplicate prevention, turn allocation, outbox event creation, clinic and working-hours validation | REST to clients; synchronous HTTP to Clinic Service; SQL to `queue_db` |
| Clinic Service (`clinic_service`, host port 8003 to container 8002) | Clinic CRUD, activation status, weekly working hours and validation of working-hour configuration | REST to clients and to the Queue Service; SQL to `clinic_db` |
| Notification Service API (`notification_service`, port 8002) | Read-only REST API over stored notifications with filters | REST to clients; SQL read to `notification_db` |
| Notification Consumer (`notification_consumer`) | Consume events, validate and deduplicate them, store notifications, deliver email or console notifications, schedule retries and dead-letter invalid/failed messages | RabbitMQ consumer; SQL to `notification_db`; SMTP to Mailpit |
| Outbox Publisher (`outbox_publisher`) | Poll pending outbox events with `FOR UPDATE SKIP LOCKED`, publish them to the RabbitMQ topic exchange with publisher confirms, mark them published, retry with backoff | SQL to `queue_db`; AMQP publish to RabbitMQ |
| PostgreSQL (`db`, port 5432) | Persistent relational storage with transactions, constraints, and advisory locks | Used by all services through separate databases |
| RabbitMQ (`rabbitmq`, AMQP 5672, UI 15673) | Durable topic exchange `clinic.events`, durable queue `clinic.notifications`, retry queue with TTL, dead-letter queue | AMQP |
| Mailpit (`mailpit`, SMTP 1025, web 8025) | Local SMTP server and web inbox for verifying real email delivery | SMTP and HTTP UI |
| Alembic migration jobs (`clinic_migrate`, `queue_migrate`, `notification_migrate`) | One-shot schema migrations before application containers start | SQL to their service database |

### 2.4 Why This Architecture and Rejected Alternatives

**Why microservices plus events.** The main consistency problem is local to one clinic and one date: turn-number allocation and duplicate patient booking. Keeping that logic inside one Queue Service with one transactional database makes the critical section simple to reason about and to test. The Clinic Service remains the single source of truth for clinic configuration, so the Queue Service validates against it instead of duplicating and drifting from clinic data. Notifications are a classic secondary concern: they can be delayed, retried, and dead-lettered without affecting whether a patient has a valid turn. The Transactional Outbox Pattern avoids the dual-write problem where a booking is committed but its event is lost if RabbitMQ is temporarily down [4].

**Rejected alternative 1: a single monolithic application with one database.** A monolith would be simpler to deploy and would avoid network calls between services, but it was rejected for three reasons. First, the course brief explicitly requires at least three services with clear responsibilities and an asynchronous broker flow [1]. Second, a notification outage or slow SMTP server could block booking requests if the monolith sent email inline, or would still require an internal queue to avoid that coupling. Third, the consistency and scaling concerns of queue management, clinic administration, and notifications are different enough that separating them gives clearer failure boundaries and independent tests. A monolith would also make it harder to demonstrate a failure of one component while the rest of the system keeps working.

**Rejected alternative 2: direct synchronous calls from the Queue Service to the Notification Service.** The Queue Service could call a Notification Service HTTP endpoint after each booking, and that endpoint could send the email. This was rejected because it couples booking availability and latency to notification delivery. If the Notification Service or SMTP is slow or down, either the patient's booking request fails after the booking was already committed, or the system needs an ad-hoc retry mechanism anyway. The broker-based flow with an outbox gives at-least-once delivery, durable buffering, and a clean retry/dead-letter path, while keeping booking responses fast (measured p50 52.69 ms for successful bookings in Section 8).

**Rejected alternative 3: a single shared database for all services.** Sharing one schema across services would make cross-service joins easy, but it would break service ownership, allow one service to corrupt another's tables, and make independent migrations and scaling harder. Separate databases were chosen even though they require an explicit REST validation call between the Queue Service and the Clinic Service.

## 3. Services and Interfaces

All three services are implemented with Python, FastAPI, Pydantic, and SQLAlchemy, and all expose OpenAPI documentation at `/docs` [6], [7], [8]. The tables below list the REST endpoints, request/response models, and the main status codes. Validation errors return HTTP 422 through FastAPI/Pydantic, and domain conflicts return HTTP 409.

### 3.1 Queue Service

The Queue Service is the core write service. It owns the `queue_bookings`, `idempotency_records`, and `outbox_events` tables in `queue_db`. Before creating a new booking it calls the Clinic Service synchronously to check that the clinic exists and is active, then checks the requested weekday and (for same-day bookings) the current time against the clinic working hours. It rejects past dates before contacting the Clinic Service. It stores the clinic name as a snapshot in the booking and event payload, so downstream notifications can display a human-readable name. It also writes an outbox event in the same database transaction as every booking, cancellation, or call-next operation.

| Method | Endpoint | Request / query / header | Response | Main status codes |
|---|---|---|---|---|
| GET | `/` | None | `{"message": "Field Clinic Queue Service is running"}` | 200 |
| POST | `/queues/book` | JSON `PatientBooking` (`patient_id`, `clinic_id`, `booking_date` default today); required header `Idempotency-Key` | Booking object (`id`, `patient_id`, `clinic_id`, `clinic_name`, `booking_date`, `turn_number`, `status`); header `Idempotent-Replayed: false/true` | 201 created/replayed; 400 past date or empty key; 404 clinic not found; 409 inactive clinic, closed day, outside hours, duplicate patient, key reused with different data, duplicate turn; 422 validation; 503 Clinic Service unavailable or invalid response |
| GET | `/queues/{clinic_id}` | Query `booking_date` (optional, default today) | `{"clinic_id", "booking_date", "queue": [...]}` ordered by turn number | 200; 422 invalid date |
| DELETE | `/queues/bookings/{booking_id}` | Path `booking_id` | Cancellation object with `booking_id`, `patient_id`, `clinic_id`, `clinic_name`, `booking_date`, `turn_number`, `status: "cancelled"`, `message` | 200; 404 booking not found; 409 booking is not waiting |
| POST | `/queues/{clinic_id}/call-next` | Path `clinic_id`; query `booking_date` (optional, default today) | Called booking object with `status: "called"`, `message` | 200; 404 no waiting patients; 422 invalid date |

The booking endpoint is the idempotent write required by the course brief. The idempotency key, SHA-256 hash of the canonical request JSON, and original response JSON are stored in `idempotency_records` inside the same transaction as the booking. Replaying the same key and data returns the stored response and marks `Idempotent-Replayed: true`; replaying the same key with different data returns 409. The Queue Service also validates that the clinic is active and open, and rejects a booking for a clinic with no working-hours configuration for the requested weekday.

### 3.2 Clinic Service

The Clinic Service owns `clinics` and `clinic_working_hours` in `clinic_db`. A clinic has a unique `clinic_id`, a name, a location, an optional description, and an `is_active` flag. Working hours are stored per weekday (0 = Monday through 6 = Sunday) with an open time, a close time, and a closed-day flag. The database enforces uniqueness of `clinic_id` and of `(clinic_id, weekday)`, and the API validates that open days have both times and that `close_time` is later than `open_time`.

| Method | Endpoint | Request / query | Response model | Main status codes |
|---|---|---|---|---|
| GET | `/` | None | Health message | 200 |
| POST | `/clinics` | `ClinicCreate`: `clinic_id`, `name`, `location`, optional `description` | `ClinicResponse`: `clinic_id`, `name`, `location`, `description`, `is_active` | 201; 409 duplicate clinic ID; 422 validation |
| GET | `/clinics` | Query `active_only` (boolean, default false) | `list[ClinicResponse]` | 200 |
| GET | `/clinics/{clinic_id}` | Path `clinic_id` | `ClinicResponse` | 200; 404 clinic not found |
| PATCH | `/clinics/{clinic_id}` | `ClinicUpdate`: optional `name`, `location`, `description`, `is_active` | `ClinicResponse` | 200; 404 clinic not found; 422 validation |
| POST | `/clinics/{clinic_id}/working-hours` | `WorkingHoursCreate`: `weekday` 0-6, optional `open_time`, `close_time`, `is_closed` | `WorkingHoursResponse`: `id`, `clinic_id`, `weekday`, `open_time`, `close_time`, `is_closed` | 200 (create or update); 404 clinic not found; 422 missing times on an open day or close time not after open time |
| GET | `/clinics/{clinic_id}/working-hours` | Path `clinic_id` | `list[WorkingHoursResponse]` ordered by weekday | 200; 404 clinic not found |

### 3.3 Notification Service

The Notification Service consists of two processes built from the same code package: the FastAPI API and the background consumer. Both use the `notifications` table in `notification_db`. The API is read-only and uses explicit Pydantic response models (`NotificationResponse`, `NotificationListResponse`, and `HealthResponse`) so that `/docs` documents the exact response shape.

| Method | Endpoint | Query parameters | Response model | Main status codes |
|---|---|---|---|---|
| GET | `/` | None | `HealthResponse`: `{"message": ...}` | 200 |
| GET | `/notifications` | Optional filters `patient_id`, `clinic_id`, `status`, `event_type` | `NotificationListResponse`: `count`, `notifications: list[NotificationResponse]` | 200; 422 invalid parameter type |
| GET | `/notifications/{notification_id}` | Path integer `notification_id` | `NotificationResponse`: `id`, `event_id`, `event_type`, `booking_id`, `patient_id`, `clinic_id`, `clinic_name`, `booking_date`, `turn_number`, `channel`, `message`, `status`, `attempts`, `last_error`, `created_at`, `sent_at` | 200; 404 notification not found |

Notification status values are `pending` (record created), `sent` (delivery completed and timestamp recorded), `failed` (a delivery attempt failed and a retry was scheduled), and `dead_lettered` (maximum attempts reached). The delivery channel is `email` in Docker Compose (Mailpit SMTP) and can be switched to `console` by configuration without changing the processing code.

### 3.4 Events and Messages

The Queue Service writes an outbox row in the same transaction as the business change. The Outbox Publisher wraps each row in a JSON envelope and publishes it to the durable topic exchange `clinic.events` with publisher confirms. The routing keys and payloads are:

| Event type | Routing key | Trigger | Payload fields | Consumer effect |
|---|---|---|---|---|
| `booking_created` | `clinic.booking_created` | Successful new booking (not a replay) | `id`, `patient_id`, `clinic_id`, `clinic_name`, `booking_date`, `turn_number`, `status` (`waiting`) | Stores a booking confirmation notification and sends an email |
| `booking_cancelled` | `clinic.booking_cancelled` | Cancellation of a waiting booking | `message`, `booking_id`, `patient_id`, `clinic_id`, `clinic_name`, `booking_date`, `turn_number`, `status` (`cancelled`) | Stores a cancellation notification and sends an email |
| `patient_called` | `clinic.patient_called` | Calling the next waiting patient | `message`, `booking_id`, `patient_id`, `clinic_id`, `clinic_name`, `booking_date`, `turn_number`, `status` (`called`) | Stores a call notification and sends an email |

The message envelope has the following shape (example for `booking_created`):

```json
{
  "event_id": 42,
  "event_type": "booking_created",
  "payload": {
    "id": 17,
    "patient_id": "PAT001",
    "clinic_id": "CLINIC001",
    "clinic_name": "Central Health Clinic",
    "booking_date": "2026-12-28",
    "turn_number": 5,
    "status": "waiting"
  },
  "created_at": "2026-12-21T10:00:00+00:00"
}
```

AMQP messages are published with `delivery_mode=2` (persistent), `content_type=application/json`, `message_id` equal to the outbox event ID, and `type` equal to the event type. The exchange `clinic.events` (topic, durable) routes `clinic.*` to the durable queue `clinic.notifications`. The consumer also declares the durable retry queue `clinic.notifications.retry` with a 5-second message TTL and dead-letter routing back to the main queue, and the durable dead-letter queue `clinic.notifications.dlq`. Retry headers carry `x-retry-count` and `x-error`. Malformed JSON, unsupported event types, and messages missing required fields are moved directly to the DLQ with an `x-error` header [11].

The Notification Service normalises the booking identifier: `booking_created` carries it as `id`, while `booking_cancelled` and `patient_called` carry `booking_id`. Both are stored in the `booking_id` column. Notification messages use the `clinic_name` when present and fall back to `clinic_id` otherwise; the message text is generated in Arabic to match the intended users.

## 4. Processes and Deployment

### 4.1 Containers and Compose Topology

Every component runs in a Docker container, and the entire system starts with one command from the repository root:

```bash
docker compose up --build -d
```

| Compose service | Image / build | Role | Published ports | Stateful? |
|---|---|---|---|---|
| `db` | `postgres:16-alpine` | PostgreSQL server with `clinic_db`, `queue_db`, `notification_db`, and test database created by `init-db/01-create-databases.sql` | 5432 | Yes: named volume `postgres_data` |
| `rabbitmq` | `rabbitmq:3-management` | Durable broker for events, retries, and DLQ | 5672, 15673 (management UI) | Yes: durable queues/exchange (in-memory container data in prototype) |
| `mailpit` | `axllent/mailpit` | Local SMTP server and web inbox | 1025, 8025 | In-memory test inbox |
| `clinic_migrate` | `clinic_service/Dockerfile` | One-shot `alembic upgrade head` for `clinic_db` | None | No |
| `queue_migrate` | `queue_service/Dockerfile` | One-shot `alembic upgrade head` for `queue_db` | None | No |
| `notification_migrate` | `notification_service/Dockerfile` | One-shot `alembic upgrade head` for `notification_db` | None | No |
| `clinic_service` | `clinic_service/Dockerfile` | Clinic FastAPI API | 8003 (host) to 8002 (container) | No: stateless |
| `queue_service` | `queue_service/Dockerfile` | Queue FastAPI API | 8001 | No: stateless |
| `outbox_publisher` | `queue_service/Dockerfile` | Background outbox publishing worker | None | No: stateless worker |
| `notification_service` | `notification_service/Dockerfile` | Notification FastAPI read API | 8002 | No: stateless |
| `notification_consumer` | `notification_service/Dockerfile` | Background RabbitMQ consumer and email sender | None | No: stateless worker |

The API containers use `restart: unless-stopped` and expose `/` health endpoints. Docker healthchecks are configured for PostgreSQL (`pg_isready`), RabbitMQ (`rabbitmq-diagnostics -q check_port_connectivity`), Mailpit (`/livez`), and all three FastAPI services. The one-shot migration services wait for PostgreSQL to become healthy; the Clinic Service waits for `clinic_migrate` to complete successfully; the Queue Service waits for `queue_migrate`, PostgreSQL, and the Clinic Service healthcheck; the Outbox Publisher and Notification Consumer wait for their migration job, PostgreSQL, RabbitMQ, and (for the consumer) Mailpit. This removes startup races on a fresh volume.

### 4.2 Statelessness and State Location

All application services and workers are stateless: they keep no booking, clinic, notification, or session data in process memory between requests. Configuration is supplied through environment variables (`DATABASE_URL`, `CLINIC_SERVICE_URL`, `QUEUE_LATENCY_SECONDS`, RabbitMQ and SMTP settings, retry limits). A request can therefore be handled by any replica, and a crashed container can be replaced without losing committed data.

All persistent state lives in the data stores:

- **`queue_db`**: `queue_bookings` (bookings, clinic name snapshot, turn numbers, statuses), `idempotency_records` (key, request hash, saved response), and `outbox_events` (pending/published event payloads and attempts).
- **`clinic_db`**: `clinics` and `clinic_working_hours`.
- **`notification_db`**: `notifications` with a unique `event_id` and delivery status, attempts, and timestamps.
- **RabbitMQ**: durable exchange `clinic.events`, main queue `clinic.notifications`, retry queue, and dead-letter queue; messages are persistent (`delivery_mode=2`).
- **PostgreSQL volume `postgres_data`**: persists all three databases across container restarts and `docker compose down` (until `docker compose down -v` removes the volume).
- **Mailpit**: stores delivered test emails in its container for inspection at `http://localhost:8025`.

Alembic migrations are stored in each service's `migrations/` directory and applied by the one-shot migration containers before the application starts. The services also keep table creation on startup as a safe fallback for standalone or test runs. Each database records the applied revision (`0001_initial`) in `alembic_version`.

### 4.3 Running Two Copies of a Service

Because the application services are stateless and share `queue_db`, two Queue Service instances can run against the same database. In Docker Compose, the application services do not use fixed `container_name` values, so an additional copy can be started on another host port without editing the stack, for example:

```bash
docker compose run --rm --no-deps -d -p 8011:8001 queue_service
```

The extra instance uses the same `queue_db`, the same Clinic Service URL, and the same PostgreSQL advisory locks. Concurrent bookings through two instances receive distinct turn numbers, and repeating the same idempotency key through the second instance returns the original booking instead of creating a duplicate (verified in Section 8.6). The `outbox_publisher` can also be scaled because it selects pending rows with `FOR UPDATE SKIP LOCKED`, and the `notification_consumer` can be scaled because notifications have a unique `event_id` and the consumer handles duplicate-key races. The prototype's README documents the single-instance startup and the extra-copy command.

## 5. Communication and Coordination

### 5.1 Synchronous vs Asynchronous Communication

| Interaction | Style | Why this choice |
|---|---|---|
| Client to Queue Service (book, view queue, cancel, call next) | Synchronous REST/JSON | The client needs an immediate decision and response (turn number, queue list, conflict error). HTTP status codes communicate validation and conflict outcomes clearly. |
| Client to Clinic Service (clinic and working-hours management) | Synchronous REST/JSON | Clinic administrators need immediate confirmation that data was saved or rejected. |
| Client to Notification Service API (read notifications) | Synchronous REST/JSON | Reading stored notifications is a simple query with no side effects. |
| Queue Service to Clinic Service (clinic existence, active status, working hours) | Synchronous HTTP GET | The booking decision depends on the current clinic configuration. The Queue Service must know before committing whether the clinic exists, is active, and is open on that weekday; accepting first and checking later would require a reservation/compensation saga and could leave invalid bookings. A synchronous call with a short timeout and bounded retries keeps the consistency decision simple. |
| Queue Service to Notification flow (booking, cancellation, patient-called events) | Asynchronous via Outbox + RabbitMQ | Notification delivery is not required to complete the booking. Decoupling means SMTP slowness or a stopped consumer does not delay or fail the patient's booking. The outbox guarantees the event is stored atomically with the booking even if the broker is temporarily down [4], [11]. |
| Notification Consumer to Mailpit | SMTP (network protocol) | Standard email delivery; failures are handled by retrying through the retry queue and eventually dead-lettering. |

The synchronous Clinic Service call is not allowed to hang indefinitely. The Queue Service calls the Clinic Service with a 1-second per-attempt timeout, up to 3 attempts, exponential backoff (0.1 s, then 0.2 s), and a 2-second total retry budget. Transport errors and HTTP 5xx responses are retried; HTTP 4xx responses (for example 404 for an unknown clinic) are not retried. If validation still fails, the Queue Service returns HTTP 503 and does not create a booking. This is a deliberate fail-closed choice: the system prefers a clear temporary error over accepting a booking that might violate current clinic configuration.

### 5.2 Booking Workflow

A new booking follows this sequence:

1. The client sends `POST /queues/book` with a JSON body and an `Idempotency-Key` header.
2. FastAPI/Pydantic validates the body and header (422 on malformed input). The Queue Service rejects past dates with 400 before calling any other service.
3. The Queue Service computes a SHA-256 hash of the canonical request and opens a PostgreSQL transaction.
4. It acquires a transaction-scoped advisory lock on the idempotency key (`pg_advisory_xact_lock(hashtext('idempotency:' || key))`). If a record already exists, the service compares the request hash: a different hash returns 409, while the same hash returns the saved response with `Idempotent-Replayed: true` and does not create another booking or outbox event.
5. For a new request, it calls the Clinic Service `GET /clinics/{clinic_id}` with the timeout/retry policy described above. A missing clinic returns 404, an inactive clinic returns 409, and an unreachable or invalid response returns 503.
6. It calls `GET /clinics/{clinic_id}/working-hours` with the same timeout/retry policy. It rejects a missing weekday or a closed day with 409. For a same-day booking it also checks that the current server time is between `open_time` and `close_time`, rejecting outside hours with 409.
7. It acquires a transaction-scoped advisory lock on `booking:{clinic_id}:{booking_date}`, which serialises concurrent bookings for the same clinic and date across all Queue Service replicas.
8. It checks whether the patient already has a booking in that clinic on that date (409 if so), finds the current maximum turn number, and assigns `max + 1`.
9. It inserts the booking (including the clinic name snapshot), the idempotency record, and the `booking_created` outbox event in the same transaction. The unique constraints `uq_clinic_daily_turn` and `uq_patient_clinic_daily` provide a second line of defence.
10. The transaction commits and the Queue Service returns 201 with the booking and `Idempotent-Replayed: false`. If anything fails before commit, the transaction rolls back, so no partial booking, idempotency record, or outbox event is stored.

Cancellation and call-next use shorter transactions with row-level locks (`SELECT ... FOR UPDATE`). Cancellation locks the booking row, checks that it is still `waiting`, changes it to `cancelled`, and inserts a `booking_cancelled` outbox event in the same transaction. Call-next selects the first waiting booking for the clinic and date ordered by turn number with `FOR UPDATE`, changes it to `called`, and inserts a `patient_called` event. These row locks prevent two staff members from cancelling the same booking or calling the same patient twice concurrently.

### 5.3 Asynchronous Event Flow, Ordering, and Delivery Guarantees

The Outbox Publisher runs a loop that selects the oldest pending outbox row with `FOR UPDATE SKIP LOCKED`, publishes it to RabbitMQ with publisher confirms, and marks it `published` with a timestamp. If publishing fails, the event stays `pending` (attempts incremented) and the publisher retries with exponential backoff from 1 second up to 30 seconds. Because the outbox row is ordered by its auto-increment `id` and the publisher handles one event at a time per worker, events are normally published in creation order. With multiple publisher replicas, `SKIP LOCKED` lets each worker process a different pending row; strict global ordering is not required for correctness because each notification is independent and carries its own booking data, and duplicate deliveries are suppressed by the unique `event_id`.

The Notification Consumer uses manual acknowledgements and `prefetch_count=1`. For each message it decodes JSON, validates the event type and required fields, and checks whether a notification with that `event_id` already exists. If it already exists and is `sent`, the message is acknowledged as a duplicate. Otherwise it creates (or reuses) the notification row, calls the delivery function, marks the notification `sent`, records the channel and timestamp, and acknowledges the message. If delivery fails, the notification is marked `failed`, the message is published to the retry queue with an incremented `x-retry-count`, and the consumer continues with other messages. After the retry TTL (5 seconds), RabbitMQ returns the message to the main queue. After three failed attempts, the message is published to the dead-letter queue and the notification is marked `dead_lettered`. Invalid messages go straight to the DLQ. If the RabbitMQ connection is lost, the consumer reconnects with exponential backoff from 1 second up to 30 seconds.

This design provides **at-least-once event delivery** from the outbox to the consumer and **effectively-once notification processing** through the unique `event_id` and status check. A crash after sending an email but before marking the notification `sent` could cause the message to be retried and the email to be sent again, which is the classic at-least-once trade-off; duplicate suppression covers the common case where the notification row is already `sent`. The event ordering seen by the consumer is the order in which the Outbox Publisher published events, which is normally outbox ID order; the notification domain does not depend on cross-booking ordering, and each booking's events carry their own `booking_id` and turn number.

### 5.4 Coordination of Shared Data

The Queue Service is the only writer of `queue_db`; the Clinic Service is the only writer of `clinic_db`; the Notification Service is the only writer of `notification_db`. The services do not share tables or take distributed locks across databases. Coordination happens in two ways:

- **Synchronous validation** for cross-service reads that affect a booking decision (clinic status and working hours). There is no cache of clinic data in the Queue Service, so a booking never uses stale working hours.
- **Asynchronous events** for propagating booking state changes to the notification domain. The event payload includes a snapshot of the clinic name and booking details, so the consumer does not need to call the Clinic Service or Queue Service while processing a message.

The only copy of data across service boundaries is this intentional denormalised snapshot (`clinic_name` and booking fields in the event and notification tables). It is a point-in-time copy for display, not a second source of truth. If a clinic is renamed later, existing bookings and notifications keep the name captured at the time of the event, which is acceptable for historical notifications and is documented in Section 6.

## 6. Replication and Consistency

### 6.1 Where Data Is Stored and Copied

The prototype uses one PostgreSQL server container but three separate logical databases, one per service. There is no PostgreSQL streaming replication or multi-node cluster in the prototype; replication in the sense of multiple service copies refers to **stateless application replicas sharing the same database**, not database replication. The data layout and copies are:

| Data | Primary store | Copies / derived copies | Owner |
|---|---|---|---|
| Clinics and working hours | `clinic_db.clinics`, `clinic_db.clinic_working_hours` | None; read synchronously by the Queue Service on each new booking | Clinic Service |
| Bookings and turn numbers | `queue_db.queue_bookings` | Clinic name and booking fields are copied into outbox events and notifications | Queue Service |
| Idempotency records | `queue_db.idempotency_records` | None | Queue Service |
| Outbox events | `queue_db.outbox_events` | Published message copies exist in RabbitMQ queues until consumed/acknowledged | Queue Service writes, Outbox Publisher publishes |
| Notifications | `notification_db.notifications` | Delivered email copies exist in Mailpit's inbox (test environment) | Notification Service |
| Service configuration | Environment variables in `compose.yaml` | Repeated in each container copy | Operator |

Multiple Queue Service replicas read and write the same `queue_db`; multiple Outbox Publisher replicas could read the same `outbox_events` using `SKIP LOCKED`; multiple Notification Consumer replicas would share `notification_db` and the RabbitMQ queue with competing consumers. Mailpit is an in-memory test inbox and is not a durable notification store.

### 6.2 Consistency Model for Bookings

For the critical booking operations the system provides **strong consistency (linearizable behaviour for the critical section)** within `queue_db`:

- PostgreSQL transactions provide atomicity and durability: the booking row, idempotency record, and outbox event either all commit or all roll back.
- Transaction-scoped advisory locks serialise concurrent operations on the same idempotency key and on the same `(clinic_id, booking_date)` pair across all Queue Service replicas. This prevents two concurrent transactions from reading the same maximum turn number and assigning it twice.
- Unique constraints `uq_clinic_daily_turn` on `(clinic_id, booking_date, turn_number)` and `uq_patient_clinic_daily` on `(patient_id, clinic_id, booking_date)` enforce the invariants at the database level even if application logic were bypassed or two transactions raced.
- Row-level locks (`SELECT ... FOR UPDATE`) serialise cancellation and call-next on the same booking.

PostgreSQL's default isolation level is `READ COMMITTED`; the explicit advisory locks and unique constraints provide the serialisation needed for the booking invariants without requiring `SERIALIZABLE` isolation for every query. If a unique constraint is violated despite the lock, the API maps `IntegrityError` to HTTP 409, so the invariant is never broken from the client's perspective.

### 6.3 Consistency Model for Notifications and Cross-Service Data

The notification flow is **eventually consistent**. When a booking commits, the outbox event is already durable, but the notification may not exist yet. The Outbox Publisher polls every 2 seconds, publishes to RabbitMQ, and the consumer stores and delivers the notification. Under normal conditions this takes a fraction of a second (the end-to-end script waits for notifications and observed them promptly); when the consumer is stopped, notifications are delayed until it restarts (measured delay 10.66 seconds including the test's deliberate wait and restart time in Section 8.5). The system guarantees that once an event is committed it is not lost, provided the `queue_db` volume and RabbitMQ durable queues survive; duplicate delivery is suppressed by the unique `event_id`.

Across services, the Queue Service validates clinic state synchronously at booking time, so a booking sees the clinic configuration that exists when the validation call completes. This is a read-your-writes-like guarantee for clinic administrators between the Clinic Service and a subsequent booking: once an administrator deactivates a clinic or changes its hours, new bookings validate against the new state because no cache is used. There is still a small race window: if an administrator deactivates a clinic after the Queue Service's validation call returns but before the booking transaction commits, that in-flight booking may still succeed. The prototype accepts this window because deactivation is rare and the alternative would require a distributed lock or version check across services; it is listed as a limitation and future work in Section 9.

### 6.4 Trade-offs Accepted

The main consistency trade-off follows the CAP/PACELC reasoning: during a network or service failure, the system chooses **consistency over availability for new bookings**. When the Clinic Service is unreachable, the Queue Service returns 503 instead of accepting a booking against possibly stale clinic data. Existing queue reads, cancellations, and call-next operations remain available because they only need `queue_db`. This keeps the "no invalid booking" invariant and makes failures explicit to the patient, at the cost of temporary booking unavailability during a Clinic Service outage.

For notifications, the system chooses **availability and decoupling over immediate consistency**: booking responses do not wait for email delivery, notifications can be delayed, and failures are retried and dead-lettered rather than blocking the booking path. The accepted trade-off is temporary staleness of the notification view and the possibility of a duplicate email in the rare crash window described in Section 5.3. The team considered this appropriate because a delayed notification is far less harmful than a lost or blocked booking.

## 7. Fault Tolerance

### 7.1 Expected Failures

The prototype is designed for the following expected failures in a field-clinic deployment: a service container stops or crashes; the network between services is slow or drops connections; the Clinic Service is temporarily unavailable during booking; RabbitMQ is temporarily down or restarts; the Notification Consumer or Outbox Publisher is stopped; PostgreSQL restarts or is briefly unreachable; the SMTP server is down or rejects mail; a client times out and retries a booking request; a message is malformed or an event is delivered twice. Power cuts and weak/interrupted client connections are important in the Gaza context [1]; the prototype addresses the server side of these failures through idempotency and durable state, while offline client synchronisation is left as future work (Section 9).

### 7.2 Component Failure Behaviour

| Failed component | Detection | System behaviour while failed | Recovery | Data loss risk |
|---|---|---|---|---|
| Queue Service | Client connection error; container healthcheck; `docker compose ps` | Clients cannot book, read queues, cancel, or call next through the API. Already committed data remains in `queue_db`. | Container restarts (`restart: unless-stopped`); clients retry with the same `Idempotency-Key`, which returns the original booking if it had committed. | None for committed data; in-flight uncommitted transactions roll back. |
| Clinic Service | Queue Service receives transport error/timeout or non-200; Clinic healthcheck fails | New bookings fail after the retry budget with HTTP 503; existing queue reads, cancellations, and call-next continue to work because they do not call the Clinic Service. | Clinic container restarts; Queue Service resumes calling it; retrying the same booking keys succeeds. Measured in Section 8.4. | None; no partial booking is created during the outage. |
| Notification Service API | Client connection error; healthcheck | Clients cannot read notifications through the API. The Notification Consumer is a separate process and continues consuming and delivering emails. | API container restarts; stored notifications are immediately readable again. | None. |
| Notification Consumer | Container stopped/crashed; RabbitMQ queue depth grows | Bookings, cancellations, and call-next still succeed; Outbox Publisher still publishes events; messages accumulate in durable `clinic.notifications`. Notifications are delayed. | Container restarts and consumes the backlog; duplicate `event_id` rows are ignored. Measured in Section 8.5. | No event loss while RabbitMQ is durable and `queue_db` persists. |
| Outbox Publisher | Container stopped/crashed; `outbox_events` pending count grows | Business writes still commit with pending outbox rows; notifications are delayed until the publisher runs. | Container restarts; publisher selects pending rows in ID order and publishes them. | No event loss; outbox rows remain in `queue_db`. |
| PostgreSQL | Service healthcheck fails; SQL errors in APIs/workers | All services that need their database fail requests (HTTP 500/503 or worker errors); no new state can be committed. | Container restarts; data persists on the `postgres_data` volume; services reconnect. | None for committed data on a persistent volume; no HA replica in prototype. |
| RabbitMQ | Healthcheck fails; pika connection/publish errors | Bookings still succeed and outbox rows remain `pending`; Outbox Publisher retries with exponential backoff (1 s to 30 s); Notification Consumer reconnects with backoff. Notifications are delayed. | Broker restarts; publisher publishes pending events after reconnect; consumer consumes them. | No event loss for events already in durable outbox; messages in memory during an unclean broker crash are not guaranteed because the broker has no persistent volume in the prototype. |
| Mailpit / SMTP | `DeliveryError` logged; notification marked `failed` | Delivery fails; the message goes to the retry queue with 5-second TTL. After three failed attempts it is moved to the DLQ and the notification is `dead_lettered`. Other messages continue to be processed. | When SMTP recovers, new messages succeed; dead-lettered messages remain in the DLQ for inspection (manual replay is future work). | Notification record remains in `notification_db` with `dead_lettered` status; email itself is not delivered. |
| Invalid or malformed event | Consumer validation exception | Message is published directly to `clinic.notifications.dlq` with `x-error` and acknowledged; no retry storm. | Operator inspects the DLQ and error header. | Event is preserved in the DLQ; no notification row is created. |
| Duplicate client request / lost reply | Client retries with same `Idempotency-Key` | Queue Service returns the stored response and `Idempotent-Replayed: true`; no duplicate booking or outbox event is created. | Not applicable; request succeeds idempotently. | None. |

### 7.3 Timeouts, Retries, and Backoff

| Mechanism | Timeout / limit | Retry / backoff policy | Protection provided |
|---|---|---|---|
| Queue Service to Clinic Service HTTP GET | 1.0 s per attempt (`CLINIC_SERVICE_TIMEOUT`) | Up to 3 attempts (`CLINIC_SERVICE_MAX_ATTEMPTS`), exponential backoff 0.1 s then 0.2 s (`CLINIC_SERVICE_BACKOFF_SECONDS`), total retry budget 2.0 s (`CLINIC_SERVICE_RETRY_BUDGET_SECONDS`); retries on transport errors and 5xx, not 4xx | Prevents a slow or stopped Clinic Service from hanging booking requests indefinitely; returns 503 after a bounded delay. In the stopped-container experiment the Docker DNS lookup itself took about 3.3 s, exceeding the 2 s retry budget, so the request failed after one attempt rather than repeating the slow lookup. |
| Outbox Publisher RabbitMQ connection | pika `connection_attempts=3`, `retry_delay=2` s, heartbeat 60 s, blocked connection timeout 30 s | Publisher loop backoff from 1 s doubling to a maximum of 30 s; events remain `pending` in PostgreSQL | Broker downtime does not lose events and does not block the booking API. |
| Outbox publishing | Publisher confirms enabled (`confirm_delivery`) | Failed publish increments attempts and leaves the row pending for the next loop | Confirms that RabbitMQ accepted the message before marking it published. |
| Notification Consumer connection | pika connection attempts 3, retry delay 2 s, heartbeat 60 s | Reconnect backoff from 1 s doubling to a maximum of 30 s | Consumer recovers automatically after a broker restart. |
| Notification delivery | SMTP timeout 10 s | Failed delivery goes to retry queue with 5 s TTL; up to 3 attempts (`NOTIFICATION_MAX_RETRY_ATTEMPTS=3`); then DLQ | Temporary SMTP failures are retried; permanent failures are isolated in the DLQ. |
| PostgreSQL operations | Connection pool pre-ping; transaction boundaries around writes | No application-level retry of failed transactions; errors return 5xx and the client can retry safely with the same idempotency key | Prevents partially committed writes and duplicate actions on retry. |
| Docker Compose healthchecks | PostgreSQL 5 s interval, 5 retries; RabbitMQ/Mailpit/API healthchecks 5 s interval, 10 retries | `depends_on` with `service_healthy` and `service_completed_successfully` | Deterministic startup ordering on a fresh volume. |

### 7.4 Idempotency and Duplicate Suppression

| Operation / message | Idempotency mechanism | What happens on duplicate |
|---|---|---|
| Booking creation (`POST /queues/book`) | Required `Idempotency-Key`; unique key in `idempotency_records`; SHA-256 request hash; saved response returned inside the same transaction; advisory lock per key | Same key and same data returns the original booking with `Idempotent-Replayed: true` and no new outbox event; same key with different data returns 409. Verified across two Queue Service instances. |
| Turn-number allocation | Transaction-scoped advisory lock on `booking:{clinic_id}:{date}` plus unique constraint `uq_clinic_daily_turn` | Concurrent bookings for the same clinic and date are serialised and receive consecutive turn numbers; a constraint violation maps to 409. |
| Duplicate patient booking | Check inside the locked transaction plus unique constraint `uq_patient_clinic_daily` | Second booking for the same patient, clinic, and date returns 409. |
| Cancellation / call-next | Row-level `SELECT ... FOR UPDATE` and status check | Cancelling an already cancelled/called booking returns 409; call-next locks the first waiting row so two concurrent calls do not select the same patient. |
| Outbox publishing | Event stays `pending` until confirmed; consumer deduplicates by `event_id`; unique constraint on `notifications.event_id` | At-least-once publishing cannot create two notification rows or two successful notifications for the same event; concurrent consumers handle the unique-key race. |
| Notification delivery failure | Notification status and attempts stored before/after delivery; retry counter in message headers | A message already marked `sent` is acknowledged as duplicate; failed attempts are tracked and bounded. |

## 8. Evaluation

### 8.1 Test Environment and Method

All experiments were run on the Docker Compose stack described in Section 4, on a single Windows development machine running Docker Desktop, using synthetic data and the script `scripts/experiment.py`. The script creates a synthetic clinic `EXPERIMENT_CLINIC` with working hours for every weekday, uses the future booking date `2026-12-28`, and measures response time from the client process with `time.perf_counter()` around each `httpx` request. Percentiles are computed by linear interpolation between sorted samples. The recorded run ID is `7D8975` (UTC timestamp `2026-12-21T11:09:02Z`), and the raw results are stored in `docs/experiment_results.json`. All measurements are end-to-end client-observed latencies on localhost and therefore include HTTP, JSON serialization, database, and (for bookings) Clinic Service validation overhead. They are not a benchmark of production hardware or a wide-area network.

The script ran four scenarios: normal load, 200 ms artificial latency injected into the Queue Service read endpoint (`QUEUE_LATENCY_SECONDS=0.2`), the Clinic Service container stopped, and the Notification Consumer container stopped. The stack was healthy before each scenario and the affected container was restarted before continuing.

### 8.2 Automated Correctness Tests

Before the experiments, the automated test suite passed with **57 tests**: 26 Queue Service tests, 13 Clinic Service tests, and 18 Notification Service tests. The Queue Service tests cover booking, queue retrieval, cancellation, call-next, duplicate prevention, concurrent bookings, idempotency replay and conflict, outbox event creation, clinic validation, working-hours validation, closed days, missing working hours, same-day outside-hours rejection, past-date rejection, clinic-name storage, and transient Clinic Service retry. The Clinic Service tests cover clinic CRUD, activation, duplicate IDs, working-hours validation, and working-hours upsert. The Notification Service tests cover event processing for all three event types, duplicate event suppression, invalid messages, retry scheduling, retry-then-success, dead-letter handling, email delivery and failure, clinic-name messages, the notification API, and OpenAPI response models.

The end-to-end script `scripts/e2e_check.py` also passed all **46 checks** on a fresh Docker Compose volume. It verified health endpoints, migrations, clinic creation and deactivation, working-hours rules, booking validation errors (unknown clinic 404, inactive clinic 409, missing idempotency key 422, closed day 409, past date 400, clinic without working hours 409), idempotent replay, duplicate patient rejection, independent numbering between clinics, cancellation, call-next, outbox publishing, notification consumption for all three event types, clinic names and Arabic message content, filtering, and six real emails delivered to Mailpit.

### 8.3 Normal Load and Injected Latency

The queue read experiment sent 50 sequential `GET /queues/EXPERIMENT_CLINIC?booking_date=2026-12-28` requests. Under normal conditions all 50 returned HTTP 200. In the latency scenario the Queue Service container was recreated with `QUEUE_LATENCY_SECONDS=0.2`, adding 200 ms of artificial sleep to each queue read; all 50 requests again returned HTTP 200.

| Metric | Normal queue reads (50 requests) | Queue reads with 200 ms injected latency (50 requests) |
|---|---:|---:|
| Successful requests | 50 / 50 (HTTP 200) | 50 / 50 (HTTP 200) |
| Average response time | 14.26 ms | 215.08 ms |
| p50 | 12.84 ms | 211.79 ms |
| p95 | 24.53 ms | 226.30 ms |
| Minimum / maximum | 8.33 / 32.59 ms | 210.01 / 294.67 ms |

The injected 200 ms latency shifted p50 by about 199 ms and p95 by about 202 ms, which confirms that the measured latency reflects the configured delay with only a small amount of overhead. Even with the injected delay, p95 remained below the 500 ms target in Section 1.5. For comparison, the 10 successful bookings in the normal scenario had an average of 66.96 ms, p50 52.69 ms, and p95 133.20 ms (min 47.55 ms, max 189.45 ms). Bookings are slower than queue reads because each new booking performs two synchronous Clinic Service HTTP calls, acquires two advisory locks, writes three rows (booking, idempotency record, outbox event), and commits a transaction; the p95 is still well below the 1-second target.

### 8.4 Failure Experiment: Clinic Service Stopped

The `clinic_service` container was stopped with `docker compose stop clinic_service`, and 20 booking requests were sent with unique synthetic patients and idempotency keys. Ten queue reads were also sent while the Clinic Service was down to test whether the read path is independent. The Clinic Service was then restarted and the same 20 booking requests were retried with the same idempotency keys; finally, the first booking was replayed once more to verify idempotency.

| Measurement | Clinic Service stopped | After Clinic Service restart |
|---|---:|---:|
| Booking requests | 20 | 20 |
| Booking HTTP status | 20 × 503 | 20 × 201 |
| Booking average | 3339.21 ms | 58.30 ms |
| Booking p50 | 3332.89 ms | 52.76 ms |
| Booking p95 | 3403.34 ms | 80.40 ms |
| Booking min / max | 3311.27 / 3417.65 ms | 47.78 / 101.18 ms |
| Queue reads while Clinic Service stopped | 10 / 10 HTTP 200; average 20.04 ms, p50 9.61 ms, p95 65.18 ms | Not applicable |
| Turn numbers after retry | Not applicable | 20 unique and consecutive turn numbers |
| Bookings visible in queue | Not applicable | 20 (one per patient, no duplicates) |
| Idempotent replay of first key | Not applicable | HTTP 201, `Idempotent-Replayed: true`, same booking ID, 12.66 ms |

The results show the intended failure behaviour. While the Clinic Service was stopped, every new booking failed with HTTP 503 and no booking was created; the queue read path remained fully available (10/10 HTTP 200). The failure latency of about 3.33 seconds is explained by Docker networking: when a container is stopped, Docker removes its DNS entry, and the name lookup itself took about 3.3 seconds in this environment. Because the retry budget is 2 seconds, the Queue Service did not repeat the slow lookup; it failed after the first attempt and returned a clear 503. When the Clinic Service was restarted, retrying the exact same idempotency keys created exactly 20 bookings with unique consecutive turn numbers, showing that failed attempts left no partial state and that retries after recovery are safe. Replaying the first key returned the original booking with the replay header instead of creating a 21st booking.

### 8.5 Failure Experiment: Notification Consumer Stopped

The `notification_consumer` container was stopped, 10 bookings were created, and the Notification Service API was polled for the first patient's notification while the consumer was stopped. The consumer was then restarted and the API was polled until the notification appeared.

| Measurement | Result |
|---|---:|
| Bookings while consumer stopped | 10 / 10 HTTP 201 |
| Booking latency while consumer stopped | Average 75.33 ms, p50 71.76 ms, p95 114.99 ms (min 50.53, max 119.53 ms) |
| Notification visible while consumer stopped | No |
| Notification after consumer restart | `booking_created`, status `sent`, channel `email`, clinic name `Experiment Clinic`, turn number 111 |
| Delay from first booking to notification visible after restart | 10,660.91 ms |

The booking API was essentially unaffected by the stopped consumer: p50 was 71.76 ms and p95 was 114.99 ms, comparable to the normal booking measurements, because booking only writes the outbox row and does not wait for RabbitMQ or SMTP. Notifications were absent while the consumer was stopped and were processed after it restarted, with the stored clinic name, email channel, and `sent` status. The measured 10.66-second delay includes the script's deliberate 2-second sleep and 4-second polling window while the consumer was stopped, plus the consumer restart and outbox polling interval; it is not a pure processing time. The key observation is that the system delayed notifications instead of losing them or blocking bookings.

### 8.6 Multi-Instance and Concurrency Tests

Two Queue Service instances were tested against the same PostgreSQL `queue_db`. Concurrent booking requests sent through the two instances received different turn numbers, and repeating the same request through the second instance returned the original booking rather than creating a duplicate. This confirms that the stateless design, the shared database, the advisory locks, the unique constraints, and the idempotency records work across replicas. The automated test suite also includes a concurrent two-thread booking test that asserts the two requests receive turn numbers `{1, 2}`.

### 8.7 Interpretation and Threats to Validity

Taken together, the experiments show that the system meets its main goals: strong consistency for bookings under concurrency and retries, bounded and explicit failure when a synchronous dependency is down, and continued booking availability with delayed but reliable notifications when the asynchronous consumer is down. The main limitations of the measurements are that they were taken on one development machine with Docker Desktop, with sequential client requests rather than a high-concurrency load generator, and with a single PostgreSQL and RabbitMQ instance. The 200 ms latency injection only affects the queue read endpoint and does not model network packet loss or partial partitions. The stopped-container test measures Docker DNS behaviour as well as application timeouts, which explains the roughly 3.3-second failure latency. Despite these limitations, the numbers are useful for comparing normal and failure behaviour and for demonstrating that timeouts, retries, idempotency, and asynchronous buffering work as designed.

## 9. Limitations and Future Work

### 9.1 Limitations of the Prototype

The prototype demonstrates the main distributed-systems concepts but is not yet ready for real clinic deployment. Its main limitations are:

- **No authentication or authorisation.** Any client can book, cancel, call the next patient, or change clinics. Real deployment needs patient/staff identity, role-based access control, and audit logging.
- **No real patient client or offline mode.** The prototype is API-only; there is no mobile app or low-bandwidth interface. For Gaza's weak and interrupted connections [1], a patient client would need local caching, store-and-forward booking requests with idempotency keys, and safe retry when connectivity returns.
- **Single PostgreSQL and RabbitMQ instances.** There is no database replication, failover, backup/restore automation, or RabbitMQ cluster. PostgreSQL data survives container restarts through the named volume, but RabbitMQ has no persistent volume in `compose.yaml`, so unacknowledged or unconsumed messages in broker memory could be lost if the broker container is removed or crashes uncleanly. Production would use durable volumes, mirrored/quorum queues, and backups.
- **No security hardening.** Traffic is plain HTTP/AMQP/SMTP inside the Docker network; there is no TLS, secret management, rate limiting, or input sanitisation beyond Pydantic validation.
- **Small cross-service race.** Clinic deactivation or working-hours changes can race with an in-flight booking between the Queue Service validation call and the booking commit. The window is small, but a version check or reservation token would close it.
- **No pagination or retention policy.** `GET /notifications` returns all matching rows, and bookings/notifications grow without archival or deletion policies.
- **Limited observability.** Logs, health endpoints, the RabbitMQ UI, and the Mailpit inbox are available, but there are no metrics, distributed tracing, or alerting. Dead-lettered notifications require manual inspection; there is no replay endpoint yet.
- **Working-hours and time assumptions.** Working hours are weekly and do not model holidays, prayer breaks, or clinic closures by date; same-day checks use the server's local clock without timezone configuration.
- **Delivery semantics.** Notification processing is at-least-once; a crash after sending an email but before marking it `sent` can resend the email. Email recipients are derived from synthetic patient IDs (`<patient_id>@fieldclinic.local`), and Mailpit is only a local test inbox.
- **Scaling limits.** Published host ports are fixed for the default single-instance stack; extra Queue Service copies need an explicit port mapping (Section 4.3). There is no load balancer in front of the services.
- **Idempotency scope.** Booking creation is idempotent, but cancellation and call-next are not protected by idempotency keys; a client that loses the response to call-next and retries could call the next patient twice. Row locks prevent two simultaneous calls from selecting the same patient, but not a sequential retry by the same staff member.

### 9.2 Future Work

| Priority | Improvement | Expected benefit |
|---|---|---|
| High | Add authentication, role-based access control, TLS, and audit logs | Safe use by real patients and staff; accountability for cancellations and clinic changes |
| High | Add a lightweight patient/staff web or mobile client with offline request queuing and safe retry using the existing `Idempotency-Key` contract | Works under weak or interrupted connectivity and power cuts |
| High | Add PostgreSQL backups/replication, RabbitMQ persistent volume and quorum queues, and health-based failover | Removes single points of failure and protects undelivered events |
| Medium | Add idempotency keys to cancel and call-next, and add an optimistic version check for clinic deactivation/hours changes | Closes the remaining duplicate-action and cross-service race windows |
| Medium | Add Prometheus metrics, structured logs, and tracing; add alerting on outbox lag, DLQ depth, and error rates | Faster detection and diagnosis of failures in production |
| Medium | Add a DLQ inspection and replay tool or endpoint | Allows operators to recover dead-lettered notifications after an SMTP outage |
| Medium | Add pagination, date-range filters, and retention/archival for bookings and notifications | Keeps the API responsive as data grows |
| Low | Add holiday/date-specific closures, timezone configuration, and support for more clinics and real SMS/email providers | Better matches real clinic schedules and notification channels |
| Low | Add contract tests and load tests with concurrent clients and network fault injection (for example Toxiproxy) | Validates behaviour under realistic load and partial network failures |

### 9.3 Conclusion

The Field Clinic Queue Management System shows how a small set of independent services can solve a real coordination problem. The Queue Service owns the critical booking invariants and enforces them with transactions, advisory locks, unique constraints, and idempotency keys. The Clinic Service owns clinic configuration and is validated synchronously so bookings respect current opening rules. The Notification Service consumes events through RabbitMQ, stores them idempotently, sends real emails through Mailpit, and handles retries and dead-letter messages. The Transactional Outbox Pattern connects the synchronous booking world to the asynchronous notification world without losing events or blocking patients. The prototype runs with one `docker compose up`, passes 57 automated tests and 46 end-to-end checks, and its measured experiments show normal p95 queue-read latency of 24.53 ms, a bounded 503 response when the Clinic Service is stopped, and continued booking availability with delayed notification delivery when the Notification Consumer is stopped.

## 10. References

[1] I. Farawneh, "Course Project: A Distributed System That Keeps Working," BSWE4321 Distributed Software Systems, 2026 (course project brief).

[2] S. Newman, *Building Microservices: Designing Fine-Grained Systems*, 2nd ed. Sebastopol, CA: O'Reilly Media, 2021.

[3] M. Kleppmann, *Designing Data-Intensive Applications*. Sebastopol, CA: O'Reilly Media, 2017.

[4] C. Richardson, "Pattern: Transactional outbox," microservices.io. [Online]. Available: https://microservices.io/patterns/data/transactional-outbox.html

[5] M. Fowler and J. Lewis, "Microservices," martinfowler.com, 2014. [Online]. Available: https://martinfowler.com/articles/microservices.html

[6] FastAPI, "FastAPI documentation." [Online]. Available: https://fastapi.tiangolo.com/

[7] Pydantic, "Pydantic documentation." [Online]. Available: https://docs.pydantic.dev/

[8] SQLAlchemy, "SQLAlchemy documentation." [Online]. Available: https://docs.sqlalchemy.org/

[9] Alembic, "Alembic documentation." [Online]. Available: https://alembic.sqlalchemy.org/

[10] PostgreSQL Global Development Group, "PostgreSQL 16 Documentation: Explicit Locking, Advisory Locks, and Constraints." [Online]. Available: https://www.postgresql.org/docs/16/explicit-locking.html

[11] RabbitMQ, "RabbitMQ Documentation: Publisher Confirms, Dead Lettering, and Time-To-Live." [Online]. Available: https://www.rabbitmq.com/docs/

[12] Docker, "Docker Compose documentation." [Online]. Available: https://docs.docker.com/compose/

[13] Mailpit, "Mailpit documentation." [Online]. Available: https://mailpit.axllent.org/

[14] HTTPX, "HTTPX documentation." [Online]. Available: https://www.python-httpx.org/

[15] Pika, "Pika documentation." [Online]. Available: https://pika.readthedocs.io/

[16] Python Software Foundation, "smtplib — SMTP protocol client" and "email — An email and MIME handling package." [Online]. Available: https://docs.python.org/3/library/smtplib.html

[17] IETF, "RFC 9110: HTTP Semantics," 2022. [Online]. Available: https://www.rfc-editor.org/rfc/rfc9110

[18] Project team, "Field Clinic Queue Management System source code and documentation," GitHub repository, 2026. [Online]. Available: https://github.com/raghad-26/field-clinic-queues

*All patient identifiers, clinic names, email addresses, and experiment records in this report are synthetic and were generated for testing. The only dataset used is the synthetic data created by the project's test and experiment scripts.*
