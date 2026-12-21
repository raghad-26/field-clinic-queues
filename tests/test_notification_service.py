import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from notification_service import config, delivery
from notification_service.consumer import process_message
from notification_service.database import Base
from notification_service.delivery import DeliveryError
from notification_service.main import app, get_db
from notification_service.models import Notification


class FakeChannel:
    def __init__(self):
        self.published = []

    def basic_publish(self, exchange, routing_key, body, properties=None):
        self.published.append({
            "exchange": exchange,
            "routing_key": routing_key,
            "body": body,
            "headers": (
                dict(properties.headers or {})
                if properties is not None
                else {}
            ),
            "delivery_mode": (
                properties.delivery_mode
                if properties is not None
                else None
            )
        })


def make_event(event_type="booking_created", event_id=1, **overrides):
    payload = {
        "id": 10,
        "patient_id": "PAT001",
        "clinic_id": "C001",
        "booking_date": "2026-12-20",
        "turn_number": 3,
        "status": "waiting"
    }

    if event_type != "booking_created":
        payload.pop("id")
        payload["booking_id"] = 10
        payload["message"] = "Event from Queue Service"
        payload["status"] = (
            "cancelled"
            if event_type == "booking_cancelled"
            else "called"
        )

    payload.update(overrides)

    return {
        "event_id": event_id,
        "event_type": event_type,
        "payload": payload,
        "created_at": "2026-12-20T10:00:00+00:00"
    }


def to_body(event):
    return json.dumps(event).encode("utf-8")


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False
    )

    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture
def api_client(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False
    )

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(
        "notification_service.main.init_db",
        lambda: None
    )
    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client, TestingSessionLocal

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_booking_created_creates_sent_notification(db_session):
    channel = FakeChannel()
    sender_calls = []

    def sender(notification):
        sender_calls.append(notification.event_id)
        return "console"

    outcome = process_message(
        channel,
        to_body(make_event(event_id=7)),
        db=db_session,
        sender=sender
    )

    assert outcome == "processed"
    assert channel.published == []

    notification = db_session.query(Notification).one()
    assert notification.event_id == 7
    assert notification.event_type == "booking_created"
    assert notification.booking_id == 10
    assert notification.patient_id == "PAT001"
    assert notification.clinic_id == "C001"
    assert notification.turn_number == 3
    assert notification.status == "sent"
    assert notification.attempts == 1
    assert notification.sent_at is not None
    assert "3" in notification.message
    assert sender_calls == [7]


def test_booking_cancelled_uses_booking_id(db_session):
    channel = FakeChannel()
    event = make_event(
        event_type="booking_cancelled",
        event_id=8
    )

    outcome = process_message(
        channel,
        to_body(event),
        db=db_session,
        sender=lambda notification: "console"
    )

    assert outcome == "processed"
    notification = db_session.query(Notification).one()
    assert notification.event_type == "booking_cancelled"
    assert notification.booking_id == 10
    assert notification.status == "sent"


def test_patient_called_creates_notification(db_session):
    channel = FakeChannel()
    event = make_event(
        event_type="patient_called",
        event_id=9
    )

    outcome = process_message(
        channel,
        to_body(event),
        db=db_session,
        sender=lambda notification: "console"
    )

    assert outcome == "processed"
    notification = db_session.query(Notification).one()
    assert notification.event_type == "patient_called"
    assert notification.booking_id == 10
    assert notification.turn_number == 3
    assert notification.status == "sent"


def test_duplicate_event_is_ignored(db_session):
    channel = FakeChannel()
    calls = []

    def sender(notification):
        calls.append(notification.event_id)
        return "console"

    body = to_body(make_event(event_id=11))

    first = process_message(
        channel, body, db=db_session, sender=sender
    )
    second = process_message(
        channel, body, db=db_session, sender=sender
    )

    assert first == "processed"
    assert second == "duplicate"
    assert db_session.query(Notification).count() == 1
    assert calls == [11]


def test_invalid_json_goes_to_dlq(db_session):
    channel = FakeChannel()

    outcome = process_message(
        channel,
        b"{not valid json",
        db=db_session
    )

    assert outcome == "dead_lettered"
    assert len(channel.published) == 1

    published = channel.published[0]
    assert published["routing_key"] == config.DLQ_NAME
    assert published["delivery_mode"] == 2
    assert "x-error" in published["headers"]
    assert db_session.query(Notification).count() == 0


def test_unsupported_event_type_goes_to_dlq(db_session):
    channel = FakeChannel()
    event = make_event()
    event["event_type"] = "unknown_event"

    outcome = process_message(
        channel,
        to_body(event),
        db=db_session
    )

    assert outcome == "dead_lettered"
    assert len(channel.published) == 1
    assert channel.published[0]["routing_key"] == config.DLQ_NAME
    assert "Unsupported" in channel.published[0]["headers"]["x-error"]
    assert db_session.query(Notification).count() == 0


def test_missing_payload_field_goes_to_dlq(db_session):
    channel = FakeChannel()
    event = make_event()
    event["payload"].pop("patient_id")

    outcome = process_message(
        channel,
        to_body(event),
        db=db_session
    )

    assert outcome == "dead_lettered"
    assert channel.published[0]["routing_key"] == config.DLQ_NAME
    assert db_session.query(Notification).count() == 0


def test_delivery_failure_moves_message_to_retry_queue(db_session):
    channel = FakeChannel()

    def failing_sender(notification):
        raise RuntimeError("delivery channel down")

    outcome = process_message(
        channel,
        to_body(make_event(event_id=12)),
        db=db_session,
        sender=failing_sender,
        max_attempts=3
    )

    assert outcome == "retried"
    assert len(channel.published) == 1

    published = channel.published[0]
    assert published["routing_key"] == config.RETRY_QUEUE_NAME
    assert published["headers"]["x-retry-count"] == 1
    assert "delivery channel down" in published["headers"]["x-error"]

    notification = db_session.query(Notification).one()
    assert notification.status == "failed"
    assert notification.attempts == 1
    assert "delivery channel down" in notification.last_error


def test_retry_then_success(db_session):
    first_channel = FakeChannel()

    def failing_sender(notification):
        raise RuntimeError("temporary failure")

    first_outcome = process_message(
        first_channel,
        to_body(make_event(event_id=13)),
        db=db_session,
        sender=failing_sender,
        max_attempts=3
    )

    assert first_outcome == "retried"

    second_channel = FakeChannel()
    retry_headers = first_channel.published[0]["headers"]

    second_outcome = process_message(
        second_channel,
        to_body(make_event(event_id=13)),
        headers=retry_headers,
        db=db_session,
        sender=lambda notification: "console",
        max_attempts=3
    )

    assert second_outcome == "processed"
    assert second_channel.published == []

    notification = db_session.query(Notification).one()
    assert notification.status == "sent"
    assert notification.attempts == 2
    assert notification.last_error is None
    assert notification.sent_at is not None


def test_max_attempts_moves_message_to_dlq(db_session):
    channel = FakeChannel()

    def failing_sender(notification):
        raise RuntimeError("permanent failure")

    event = make_event(event_id=14)

    first = process_message(
        channel,
        to_body(event),
        db=db_session,
        sender=failing_sender,
        max_attempts=3
    )
    assert first == "retried"

    second = process_message(
        channel,
        to_body(event),
        headers=channel.published[-1]["headers"],
        db=db_session,
        sender=failing_sender,
        max_attempts=3
    )
    assert second == "retried"

    third = process_message(
        channel,
        to_body(event),
        headers=channel.published[-1]["headers"],
        db=db_session,
        sender=failing_sender,
        max_attempts=3
    )
    assert third == "dead_lettered"

    assert channel.published[-1]["routing_key"] == config.DLQ_NAME
    assert channel.published[-1]["headers"]["x-retry-count"] == 3

    notification = db_session.query(Notification).one()
    assert notification.status == "dead_lettered"
    assert notification.attempts == 3
    assert "permanent failure" in notification.last_error


def test_api_health_check(api_client):
    client, _ = api_client
    response = client.get("/")

    assert response.status_code == 200
    assert "Notification Service" in response.json()["message"]


def test_openapi_documents_response_models(api_client):
    client, _ = api_client
    response = client.get("/openapi.json")

    assert response.status_code == 200
    schemas = response.json()["components"]["schemas"]
    assert "NotificationResponse" in schemas
    assert "NotificationListResponse" in schemas
    list_schema = response.json()["paths"]["/notifications"]["get"]
    assert list_schema["responses"]["200"]["content"][
        "application/json"
    ]["schema"]["$ref"].endswith("/NotificationListResponse")


def test_api_lists_filters_and_returns_notification(api_client):
    client, session_factory = api_client

    with session_factory() as db:
        process_message(
            FakeChannel(),
            to_body(make_event(event_id=21)),
            db=db,
            sender=lambda notification: "console"
        )
        process_message(
            FakeChannel(),
            to_body(make_event(
                event_type="booking_cancelled",
                event_id=22,
                patient_id="PAT002"
            )),
            db=db,
            sender=lambda notification: "console"
        )

    response = client.get("/notifications")
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 2

    filtered = client.get(
        "/notifications",
        params={"patient_id": "PAT002"}
    )
    assert filtered.status_code == 200
    assert filtered.json()["count"] == 1
    assert filtered.json()["notifications"][0]["event_type"] == (
        "booking_cancelled"
    )

    by_type = client.get(
        "/notifications",
        params={"event_type": "booking_created", "status": "sent"}
    )
    assert by_type.json()["count"] == 1

    notification_id = body["notifications"][0]["id"]
    single = client.get(f"/notifications/{notification_id}")
    assert single.status_code == 200
    assert single.json()["id"] == notification_id
    assert single.json()["patient_id"] == "PAT001"

    missing = client.get("/notifications/9999")
    assert missing.status_code == 404


def test_notification_uses_clinic_name_when_present(db_session):
    channel = FakeChannel()
    event = make_event(
        event_id=23,
        clinic_name="Clinic A"
    )

    outcome = process_message(
        channel,
        to_body(event),
        db=db_session,
        sender=lambda notification: "console"
    )

    assert outcome == "processed"
    notification = db_session.query(Notification).one()
    assert notification.clinic_id == "C001"
    assert notification.clinic_name == "Clinic A"
    assert "Clinic A" in notification.message
    assert "C001" not in notification.message


def test_notification_message_falls_back_to_clinic_id(db_session):
    channel = FakeChannel()

    outcome = process_message(
        channel,
        to_body(make_event(event_id=24)),
        db=db_session,
        sender=lambda notification: "console"
    )

    assert outcome == "processed"
    notification = db_session.query(Notification).one()
    assert notification.clinic_name is None
    assert "C001" in notification.message


def test_email_delivery_channel(monkeypatch):
    sent_messages = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            self.host = host
            self.port = port
            self.timeout = timeout

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def send_message(self, message):
            sent_messages.append((self.host, self.port, message))

    monkeypatch.setenv("NOTIFICATION_CHANNEL", "email")
    monkeypatch.setenv("SMTP_HOST", "mailpit")
    monkeypatch.setenv("SMTP_PORT", "1025")
    monkeypatch.setenv("SMTP_FROM", "clinic@test.local")
    monkeypatch.setenv("NOTIFICATION_SIMULATE_FAILURE", "false")
    monkeypatch.setattr("notification_service.delivery.smtplib.SMTP", FakeSMTP)

    notification = SimpleNamespace(
        event_id=31,
        event_type="booking_created",
        patient_id="PAT001",
        clinic_id="C001",
        clinic_name="Clinic A",
        turn_number=3,
        message="تم تأكيد حجزك"
    )

    channel = delivery.send_notification(notification)

    assert channel == "email"
    assert len(sent_messages) == 1
    host, port, message = sent_messages[0]
    assert host == "mailpit"
    assert port == 1025
    assert message["To"] == "PAT001@fieldclinic.local"
    assert message["From"] == "clinic@test.local"
    assert "booking_created" in message["Subject"]
    assert "تم تأكيد حجزك" in message.get_content()


def test_email_delivery_uses_patient_id_if_it_is_an_email(monkeypatch):
    sent_messages = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def send_message(self, message):
            sent_messages.append(message)

    monkeypatch.setenv("NOTIFICATION_CHANNEL", "email")
    monkeypatch.setattr("notification_service.delivery.smtplib.SMTP", FakeSMTP)

    notification = SimpleNamespace(
        event_id=32,
        event_type="patient_called",
        patient_id="patient@example.com",
        clinic_id="C001",
        clinic_name=None,
        turn_number=1,
        message="حان دورك"
    )

    assert delivery.send_notification(notification) == "email"
    assert sent_messages[0]["To"] == "patient@example.com"


def test_email_delivery_failure_raises_delivery_error(monkeypatch):
    class FailingSMTP:
        def __init__(self, host, port, timeout=None):
            raise OSError("SMTP server unavailable")

    monkeypatch.setenv("NOTIFICATION_CHANNEL", "email")
    monkeypatch.setattr("notification_service.delivery.smtplib.SMTP", FailingSMTP)

    notification = SimpleNamespace(
        event_id=33,
        event_type="booking_created",
        patient_id="PAT001",
        clinic_id="C001",
        clinic_name=None,
        turn_number=1,
        message="تم تأكيد حجزك"
    )

    with pytest.raises(DeliveryError, match="SMTP server unavailable"):
        delivery.send_notification(notification)
