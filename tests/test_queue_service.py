// Queue service - developed by Raghad
import pytest
import httpx

from datetime import date, datetime, timedelta
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from queue_service.database import Base
from queue_service.models import (
    QueueBooking,
    IdempotencyRecord,
    OutboxEvent
)
from queue_service.main import app, get_db


TEST_DATABASE_URL = (
    "postgresql+psycopg2://clinic_user:clinic_dev_password"
    "@localhost:5432/field_clinic_test_db"
)

test_engine = create_engine(
    TEST_DATABASE_URL,
    pool_pre_ping=True
)

TestingSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=test_engine
)

Base.metadata.create_all(bind=test_engine)

FUTURE_DATE = (date.today() + timedelta(days=7)).isoformat()
FUTURE_DATE_2 = (date.today() + timedelta(days=8)).isoformat()


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


def mock_active_clinic(clinic_id):
    return SimpleNamespace(
        status_code=200,
        json=lambda: {
            "clinic_id": clinic_id,
            "name": "Test Clinic",
            "location": "Test Location",
            "description": "Test clinic",
            "is_active": True
        }
    )


def mock_working_hours(
    weekday=None,
    is_closed=False,
    open_time="08:00:00",
    close_time="20:00:00"
):
    if weekday is None:
        return [
            {
                "id": day + 1,
                "clinic_id": "C001",
                "weekday": day,
                "open_time": None if is_closed else open_time,
                "close_time": None if is_closed else close_time,
                "is_closed": is_closed
            }
            for day in range(7)
        ]

    return [
        {
            "id": 1,
            "clinic_id": "C001",
            "weekday": weekday,
            "open_time": None if is_closed else open_time,
            "close_time": None if is_closed else close_time,
            "is_closed": is_closed
        }
    ]


def fake_clinic_service_get(
    working_hours=None,
    clinic_status_code=200
):
    def fake_get(url, timeout):
        if url.endswith("/working-hours"):
            if isinstance(working_hours, Exception):
                raise working_hours
            if isinstance(working_hours, SimpleNamespace):
                return working_hours
            return SimpleNamespace(
                status_code=200,
                json=lambda: (
                    working_hours
                    if working_hours is not None
                    else mock_working_hours()
                )
            )
        if clinic_status_code == 200:
            return mock_active_clinic(url.rstrip("/").split("/")[-1])
        return SimpleNamespace(
            status_code=clinic_status_code,
            json=lambda: {"detail": "Clinic not found"}
        )

    return fake_get


@pytest.fixture
def client(monkeypatch):

    # Mock Clinic Service so tests do not depend on Docker
    monkeypatch.setattr(
        "queue_service.main.httpx.get",
        fake_clinic_service_get()
    )

    with TestingSessionLocal() as db:
        db.query(OutboxEvent).delete()
        db.query(IdempotencyRecord).delete()
        db.query(QueueBooking).delete()
        db.commit()

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


# Basic booking tests


def test_book_new_turn(client):
    response = client.post(
        "/queues/book",
        json={
            "patient_id": "TEST001",
            "clinic_id": "C001",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-new-001"}
    )

    assert response.status_code == 201
    assert response.json()["turn_number"] == 1


def test_get_clinic_queue(client):
    client.post(
        "/queues/book",
        json={
            "patient_id": "TEST001",
            "clinic_id": "C001",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-queue-001"}
    )

    response = client.get(
        "/queues/C001",
        params={"booking_date": FUTURE_DATE}
    )

    assert response.status_code == 200
    assert len(response.json()["queue"]) == 1
    assert response.json()["queue"][0]["patient_id"] == "TEST001"


def test_prevent_duplicate_booking(client):
    booking = {
        "patient_id": "TEST001",
        "clinic_id": "C001",
        "booking_date": FUTURE_DATE
    }

    first_response = client.post(
        "/queues/book",
        json=booking,
        headers={"Idempotency-Key": "test-duplicate-001"}
    )

    second_response = client.post(
        "/queues/book",
        json=booking,
        headers={"Idempotency-Key": "test-duplicate-002"}
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409


def test_assign_next_turn_number(client):
    first_response = client.post(
        "/queues/book",
        json={
            "patient_id": "TEST001",
            "clinic_id": "C001",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-turn-001"}
    )

    second_response = client.post(
        "/queues/book",
        json={
            "patient_id": "TEST002",
            "clinic_id": "C001",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-turn-002"}
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 201
    assert first_response.json()["turn_number"] == 1
    assert second_response.json()["turn_number"] == 2


def test_turn_numbers_are_independent_between_clinics(client):
    response = client.post(
        "/queues/book",
        json={
            "patient_id": "TEST001",
            "clinic_id": "C002",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-clinic-001"}
    )

    assert response.status_code == 201
    assert response.json()["turn_number"] == 1


# Clinic Service integration validation tests


def test_booking_rejected_when_clinic_not_found(client, monkeypatch):
    monkeypatch.setattr(
        "queue_service.main.httpx.get",
        lambda url, timeout: SimpleNamespace(
            status_code=404,
            json=lambda: {"detail": "Clinic not found"}
        )
    )

    response = client.post(
        "/queues/book",
        json={
            "patient_id": "TEST404",
            "clinic_id": "UNKNOWN",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-clinic-404"}
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Clinic not found"


def test_booking_rejected_when_clinic_is_inactive(client, monkeypatch):
    monkeypatch.setattr(
        "queue_service.main.httpx.get",
        lambda url, timeout: SimpleNamespace(
            status_code=200,
            json=lambda: {
                "clinic_id": "INACTIVE001",
                "is_active": False
            }
        )
    )

    response = client.post(
        "/queues/book",
        json={
            "patient_id": "TEST_INACTIVE",
            "clinic_id": "INACTIVE001",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-inactive-001"}
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Clinic is inactive"


def test_booking_returns_503_when_clinic_service_unavailable(
    client,
    monkeypatch
):
    def raise_connection_error(url, timeout):
        raise httpx.ConnectError("Clinic Service unavailable")

    monkeypatch.setattr(
        "queue_service.main.httpx.get",
        raise_connection_error
    )

    response = client.post(
        "/queues/book",
        json={
            "patient_id": "TEST_UNAVAILABLE",
            "clinic_id": "C001",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-unavailable-001"}
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Clinic Service is unavailable"


def test_booking_retries_transient_clinic_connection_error(
    client,
    monkeypatch
):
    monkeypatch.setattr(
        "queue_service.main.CLINIC_SERVICE_BACKOFF_SECONDS",
        0.0
    )
    calls = {"count": 0}

    def flaky_get(url, timeout):
        calls["count"] += 1
        if calls["count"] == 1:
            raise httpx.ConnectError("Temporary connection failure")
        return fake_clinic_service_get()(url, timeout)

    monkeypatch.setattr("queue_service.main.httpx.get", flaky_get)

    response = client.post(
        "/queues/book",
        json={
            "patient_id": "TEST_RETRY",
            "clinic_id": "C001",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-retry-001"}
    )

    assert response.status_code == 201
    assert calls["count"] >= 2


# Cancellation tests


def test_cancel_waiting_booking(client):
    booking_response = client.post(
        "/queues/book",
        json={
            "patient_id": "TEST001",
            "clinic_id": "C001",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-cancel-001"}
    )

    assert booking_response.status_code == 201

    booking_id = booking_response.json()["id"]

    response = client.delete(
        f"/queues/bookings/{booking_id}"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"


def test_cancel_already_cancelled_booking(client):
    booking_response = client.post(
        "/queues/book",
        json={
            "patient_id": "TEST001",
            "clinic_id": "C001",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-cancel-002"}
    )

    booking_id = booking_response.json()["id"]

    first_cancel = client.delete(
        f"/queues/bookings/{booking_id}"
    )

    second_cancel = client.delete(
        f"/queues/bookings/{booking_id}"
    )

    assert first_cancel.status_code == 200
    assert second_cancel.status_code == 409


# Call next tests


def test_call_next_patient(client):
    booking_response = client.post(
        "/queues/book",
        json={
            "patient_id": "TEST001",
            "clinic_id": "C001",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-call-001"}
    )

    assert booking_response.status_code == 201

    response = client.post(
        "/queues/C001/call-next",
        params={"booking_date": FUTURE_DATE}
    )

    assert response.status_code == 200
    assert response.json()["patient_id"] == "TEST001"
    assert response.json()["status"] == "called"


def test_call_next_empty_queue(client):
    response = client.post(
        "/queues/C001/call-next"
    )

    assert response.status_code == 404


# Idempotency tests


def test_idempotency_replays_same_booking(client):
    booking = {
        "patient_id": "TEST001",
        "clinic_id": "C001",
        "booking_date": FUTURE_DATE
    }

    first_response = client.post(
        "/queues/book",
        json=booking,
        headers={"Idempotency-Key": "test-replay-001"}
    )

    second_response = client.post(
        "/queues/book",
        json=booking,
        headers={"Idempotency-Key": "test-replay-001"}
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 201
    assert first_response.json()["id"] == second_response.json()["id"]
    assert first_response.json()["turn_number"] == second_response.json()["turn_number"]
    assert second_response.headers["Idempotent-Replayed"] == "true"


def test_idempotency_rejects_different_data(client):
    first_response = client.post(
        "/queues/book",
        json={
            "patient_id": "TEST001",
            "clinic_id": "C001",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-reuse-001"}
    )

    second_response = client.post(
        "/queues/book",
        json={
            "patient_id": "TEST002",
            "clinic_id": "C001",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-reuse-001"}
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409


def test_concurrent_bookings_get_different_turn_numbers(client):

    def make_booking(patient_id, key):
        with TestClient(app) as concurrent_client:
            return concurrent_client.post(
                "/queues/book",
                json={
                    "patient_id": patient_id,
                    "clinic_id": "C010",
                    "booking_date": FUTURE_DATE_2
                },
                headers={"Idempotency-Key": key}
            )

    with ThreadPoolExecutor(max_workers=2) as executor:
        future1 = executor.submit(
            make_booking,
            "CONCURRENT001",
            "concurrent-key-001"
        )

        future2 = executor.submit(
            make_booking,
            "CONCURRENT002",
            "concurrent-key-002"
        )

        response1 = future1.result()
        response2 = future2.result()

    assert response1.status_code == 201
    assert response2.status_code == 201

    turn_numbers = {
        response1.json()["turn_number"],
        response2.json()["turn_number"]
    }

    assert turn_numbers == {1, 2}


# Outbox tests


def test_booking_creates_outbox_event(client):
    response = client.post(
        "/queues/book",
        json={
            "patient_id": "OUTBOX001",
            "clinic_id": "C020",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "outbox-booking-001"}
    )

    assert response.status_code == 201

    with TestingSessionLocal() as db:
        events = db.query(OutboxEvent).filter_by(
            event_type="booking_created"
        ).all()

        assert len(events) == 1
        assert events[0].payload["patient_id"] == "OUTBOX001"
        assert events[0].status == "pending"


def test_idempotency_replay_does_not_create_duplicate_outbox_event(client):
    booking = {
        "patient_id": "OUTBOX002",
        "clinic_id": "C020",
        "booking_date": FUTURE_DATE
    }

    first_response = client.post(
        "/queues/book",
        json=booking,
        headers={"Idempotency-Key": "outbox-replay-001"}
    )

    second_response = client.post(
        "/queues/book",
        json=booking,
        headers={"Idempotency-Key": "outbox-replay-001"}
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 201

    with TestingSessionLocal() as db:
        events = db.query(OutboxEvent).filter_by(
            event_type="booking_created"
        ).all()

        assert len(events) == 1


def test_cancellation_creates_outbox_event(client):
    booking_response = client.post(
        "/queues/book",
        json={
            "patient_id": "OUTBOX003",
            "clinic_id": "C020",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "outbox-cancel-booking-001"}
    )

    assert booking_response.status_code == 201

    booking_id = booking_response.json()["id"]

    cancel_response = client.delete(
        f"/queues/bookings/{booking_id}"
    )

    assert cancel_response.status_code == 200

    with TestingSessionLocal() as db:
        events = db.query(OutboxEvent).filter_by(
            event_type="booking_cancelled"
        ).all()

        assert len(events) == 1
        assert events[0].payload["booking_id"] == booking_id
        assert events[0].status == "pending"


def test_call_next_creates_outbox_event(client):
    booking_response = client.post(
        "/queues/book",
        json={
            "patient_id": "OUTBOX004",
            "clinic_id": "C020",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "outbox-call-booking-001"}
    )

    assert booking_response.status_code == 201

    response = client.post(
        "/queues/C020/call-next",
        params={"booking_date": FUTURE_DATE}
    )

    assert response.status_code == 200

    with TestingSessionLocal() as db:
        events = db.query(OutboxEvent).filter_by(
            event_type="patient_called"
        ).all()

        assert len(events) == 1
        assert events[0].payload["patient_id"] == "OUTBOX004"
        assert events[0].status == "pending"


# Working hours, past date, and clinic name tests


def test_booking_rejected_on_closed_day(client, monkeypatch):
    target_weekday = date.fromisoformat(FUTURE_DATE).weekday()
    monkeypatch.setattr(
        "queue_service.main.httpx.get",
        fake_clinic_service_get(
            working_hours=mock_working_hours(
                weekday=target_weekday,
                is_closed=True
            )
        )
    )

    response = client.post(
        "/queues/book",
        json={
            "patient_id": "CLOSED001",
            "clinic_id": "C001",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-closed-day-001"}
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Clinic is closed on this day"


def test_booking_rejected_when_working_hours_missing(client, monkeypatch):
    monkeypatch.setattr(
        "queue_service.main.httpx.get",
        fake_clinic_service_get(working_hours=[])
    )

    response = client.post(
        "/queues/book",
        json={
            "patient_id": "MISSINGHOURS001",
            "clinic_id": "C001",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-missing-hours-001"}
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Clinic is closed on this day"


def test_booking_rejected_outside_working_hours_today(client, monkeypatch):
    now = datetime.now()
    open_time = (now - timedelta(hours=2)).time().replace(
        microsecond=0
    ).isoformat()
    close_time = (now - timedelta(hours=1)).time().replace(
        microsecond=0
    ).isoformat()

    monkeypatch.setattr(
        "queue_service.main.httpx.get",
        fake_clinic_service_get(
            working_hours=mock_working_hours(
                weekday=now.weekday(),
                open_time=open_time,
                close_time=close_time
            )
        )
    )

    response = client.post(
        "/queues/book",
        json={
            "patient_id": "OUTSIDE001",
            "clinic_id": "C001",
            "booking_date": now.date().isoformat()
        },
        headers={"Idempotency-Key": "test-outside-hours-001"}
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Clinic is currently closed"


def test_booking_rejected_for_past_date(client):
    past_date = (date.today() - timedelta(days=1)).isoformat()

    response = client.post(
        "/queues/book",
        json={
            "patient_id": "PAST001",
            "clinic_id": "C001",
            "booking_date": past_date
        },
        headers={"Idempotency-Key": "test-past-date-001"}
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Booking date cannot be in the past"


def test_booking_returns_503_when_working_hours_unavailable(
    client,
    monkeypatch
):
    monkeypatch.setattr(
        "queue_service.main.httpx.get",
        fake_clinic_service_get(
            working_hours=SimpleNamespace(
                status_code=500,
                json=lambda: {"detail": "Internal error"}
            )
        )
    )

    response = client.post(
        "/queues/book",
        json={
            "patient_id": "HOURS503",
            "clinic_id": "C001",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-hours-503-001"}
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Unable to validate clinic working hours"


def test_booking_stores_clinic_name_in_booking_and_event(client):
    response = client.post(
        "/queues/book",
        json={
            "patient_id": "CLINICNAME001",
            "clinic_id": "C030",
            "booking_date": FUTURE_DATE
        },
        headers={"Idempotency-Key": "test-clinic-name-001"}
    )

    assert response.status_code == 201
    assert response.json()["clinic_name"] == "Test Clinic"

    queue_response = client.get(
        "/queues/C030",
        params={"booking_date": FUTURE_DATE}
    )
    assert queue_response.status_code == 200
    assert queue_response.json()["queue"][0]["clinic_name"] == "Test Clinic"

    with TestingSessionLocal() as db:
        event = db.query(OutboxEvent).filter_by(
            event_type="booking_created"
        ).order_by(OutboxEvent.id.desc()).first()

        assert event.payload["clinic_name"] == "Test Clinic"
