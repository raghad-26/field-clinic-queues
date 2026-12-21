"""
Automated end-to-end check for the complete Field Clinic system.

Run this script while the Docker Compose stack is running:

    python scripts/e2e_check.py

The script uses unique IDs for each run, so it can be executed repeatedly
without resetting the database or the Mailpit inbox.
"""

import sys
import time
import uuid
from datetime import date, timedelta

import httpx


CLINIC_URL = "http://localhost:8003"
QUEUE_URL = "http://localhost:8001"
NOTIFICATION_URL = "http://localhost:8002"
MAILPIT_URL = "http://localhost:8025"

client = httpx.Client(timeout=10.0)
passed = 0


def check(name, condition, extra=""):
    global passed
    if condition:
        passed += 1
        print(f"PASS: {name} {extra}".rstrip())
    else:
        print(f"FAIL: {name} {extra}".rstrip())
        sys.exit(1)


def wait_for(predicate, timeout=25, interval=1):
    deadline = time.time() + timeout
    last_value = None
    while time.time() < deadline:
        last_value = predicate()
        if last_value:
            return last_value
        time.sleep(interval)
    return last_value


def run_checks():
    run_id = uuid.uuid4().hex[:6].upper()

    clinic_a = f"E2E-A-{run_id}"
    clinic_b = f"E2E-B-{run_id}"
    clinic_c = f"E2E-C-{run_id}"

    pat1 = f"PAT1-{run_id}"
    pat2 = f"PAT2-{run_id}"
    pat3 = f"PAT3-{run_id}"

    booking_date = (date.today() + timedelta(days=2)).isoformat()
    closed_date = (date.today() + timedelta(days=3)).isoformat()
    past_date = (date.today() - timedelta(days=1)).isoformat()
    target_weekday = date.fromisoformat(booking_date).weekday()
    closed_weekday = date.fromisoformat(closed_date).weekday()

    def key(name):
        return f"{run_id}-{name}"

    # 1. Health checks
    for name, url in [
        ("clinic", CLINIC_URL),
        ("queue", QUEUE_URL),
        ("notification", NOTIFICATION_URL),
        ("mailpit", MAILPIT_URL),
    ]:
        path = "/livez" if name == "mailpit" else "/"
        response = client.get(url + path)
        check(f"{name} health", response.status_code == 200, response.text)

    # 2. Clinic service
    response = client.post(
        f"{CLINIC_URL}/clinics",
        json={
            "clinic_id": clinic_a,
            "name": "Clinic A",
            "location": "Gaza",
            "description": "Field clinic A",
        },
    )
    check("create clinic A", response.status_code == 201, response.text)

    response = client.post(
        f"{CLINIC_URL}/clinics",
        json={
            "clinic_id": clinic_b,
            "name": "Clinic B",
            "location": "Rafah",
        },
    )
    check("create clinic B", response.status_code == 201, response.text)

    response = client.post(
        f"{CLINIC_URL}/clinics",
        json={
            "clinic_id": clinic_c,
            "name": "Clinic C",
            "location": "Khan Younis",
        },
    )
    check("create clinic C", response.status_code == 201, response.text)

    response = client.patch(
        f"{CLINIC_URL}/clinics/{clinic_c}",
        json={"is_active": False},
    )
    check(
        "deactivate clinic C",
        response.status_code == 200 and response.json()["is_active"] is False,
        response.text,
    )

    response = client.post(
        f"{CLINIC_URL}/clinics/{clinic_a}/working-hours",
        json={
            "weekday": target_weekday,
            "open_time": "08:00:00",
            "close_time": "14:00:00",
            "is_closed": False,
        },
    )
    check("set open working hours for clinic A", response.status_code == 200, response.text)

    response = client.post(
        f"{CLINIC_URL}/clinics/{clinic_a}/working-hours",
        json={"weekday": closed_weekday, "is_closed": True},
    )
    check("set closed day for clinic A", response.status_code == 200, response.text)

    response = client.get(f"{CLINIC_URL}/clinics/{clinic_a}/working-hours")
    check(
        "get working hours for clinic A",
        response.status_code == 200 and len(response.json()) == 2,
        response.text,
    )

    # 3. Queue validation errors
    response = client.post(
        f"{QUEUE_URL}/queues/book",
        json={
            "patient_id": f"PX-{run_id}",
            "clinic_id": f"UNKNOWN-{run_id}",
            "booking_date": booking_date,
        },
        headers={"Idempotency-Key": key("bad-clinic")},
    )
    check("booking unknown clinic -> 404", response.status_code == 404, response.text)

    response = client.post(
        f"{QUEUE_URL}/queues/book",
        json={
            "patient_id": f"PX-{run_id}",
            "clinic_id": clinic_c,
            "booking_date": booking_date,
        },
        headers={"Idempotency-Key": key("inactive-clinic")},
    )
    check("booking inactive clinic -> 409", response.status_code == 409, response.text)

    response = client.post(
        f"{QUEUE_URL}/queues/book",
        json={
            "patient_id": f"PX-{run_id}",
            "clinic_id": clinic_a,
            "booking_date": booking_date,
        },
    )
    check("booking without idempotency key -> 422", response.status_code == 422, response.text)

    response = client.post(
        f"{QUEUE_URL}/queues/book",
        json={
            "patient_id": f"PX-{run_id}",
            "clinic_id": clinic_a,
            "booking_date": closed_date,
        },
        headers={"Idempotency-Key": key("closed-day")},
    )
    check(
        "booking on closed day -> 409",
        response.status_code == 409
        and response.json()["detail"] == "Clinic is closed on this day",
        response.text,
    )

    response = client.post(
        f"{QUEUE_URL}/queues/book",
        json={
            "patient_id": f"PX-{run_id}",
            "clinic_id": clinic_a,
            "booking_date": past_date,
        },
        headers={"Idempotency-Key": key("past-date")},
    )
    check(
        "booking past date -> 400",
        response.status_code == 400
        and response.json()["detail"] == "Booking date cannot be in the past",
        response.text,
    )

    response = client.post(
        f"{QUEUE_URL}/queues/book",
        json={
            "patient_id": f"PX-{run_id}",
            "clinic_id": clinic_b,
            "booking_date": booking_date,
        },
        headers={"Idempotency-Key": key("no-hours")},
    )
    check(
        "booking clinic without working hours -> 409",
        response.status_code == 409
        and response.json()["detail"] == "Clinic is closed on this day",
        response.text,
    )

    response = client.post(
        f"{CLINIC_URL}/clinics/{clinic_b}/working-hours",
        json={
            "weekday": target_weekday,
            "open_time": "08:00:00",
            "close_time": "14:00:00",
            "is_closed": False,
        },
    )
    check("set open working hours for clinic B", response.status_code == 200, response.text)

    # 4. Booking flow
    response = client.post(
        f"{QUEUE_URL}/queues/book",
        json={
            "patient_id": pat1,
            "clinic_id": clinic_a,
            "booking_date": booking_date,
        },
        headers={"Idempotency-Key": key("pat1")},
    )
    check(
        "book PAT1 clinic A -> turn 1",
        response.status_code == 201
        and response.json()["turn_number"] == 1
        and response.json()["clinic_name"] == "Clinic A",
        response.text,
    )
    b1 = response.json()
    check("replayed header false", response.headers.get("Idempotent-Replayed") == "false")

    response = client.post(
        f"{QUEUE_URL}/queues/book",
        json={
            "patient_id": pat1,
            "clinic_id": clinic_a,
            "booking_date": booking_date,
        },
        headers={"Idempotency-Key": key("pat1")},
    )
    check(
        "idempotent replay same booking",
        response.status_code == 201
        and response.json()["id"] == b1["id"]
        and response.json()["turn_number"] == 1
        and response.headers.get("Idempotent-Replayed") == "true",
        response.text,
    )

    response = client.post(
        f"{QUEUE_URL}/queues/book",
        json={
            "patient_id": f"PAT9-{run_id}",
            "clinic_id": clinic_a,
            "booking_date": booking_date,
        },
        headers={"Idempotency-Key": key("pat1")},
    )
    check("same key different data -> 409", response.status_code == 409, response.text)

    response = client.post(
        f"{QUEUE_URL}/queues/book",
        json={
            "patient_id": pat1,
            "clinic_id": clinic_a,
            "booking_date": booking_date,
        },
        headers={"Idempotency-Key": key("pat1-other")},
    )
    check("duplicate patient booking -> 409", response.status_code == 409, response.text)

    response = client.post(
        f"{QUEUE_URL}/queues/book",
        json={
            "patient_id": pat2,
            "clinic_id": clinic_a,
            "booking_date": booking_date,
        },
        headers={"Idempotency-Key": key("pat2")},
    )
    check(
        "book PAT2 clinic A -> turn 2",
        response.status_code == 201 and response.json()["turn_number"] == 2,
        response.text,
    )
    b2 = response.json()

    response = client.post(
        f"{QUEUE_URL}/queues/book",
        json={
            "patient_id": pat3,
            "clinic_id": clinic_b,
            "booking_date": booking_date,
        },
        headers={"Idempotency-Key": key("pat3")},
    )
    check(
        "book PAT3 clinic B -> turn 1",
        response.status_code == 201 and response.json()["turn_number"] == 1,
        response.text,
    )
    b3 = response.json()

    response = client.get(
        f"{QUEUE_URL}/queues/{clinic_a}",
        params={"booking_date": booking_date},
    )
    queue = response.json()["queue"]
    check(
        "view queue clinic A",
        response.status_code == 200
        and [item["patient_id"] for item in queue] == [pat1, pat2]
        and all(item["clinic_name"] == "Clinic A" for item in queue),
        response.text,
    )

    response = client.delete(f"{QUEUE_URL}/queues/bookings/{b2['id']}")
    check(
        "cancel PAT2",
        response.status_code == 200 and response.json()["status"] == "cancelled",
        response.text,
    )

    response = client.delete(f"{QUEUE_URL}/queues/bookings/{b2['id']}")
    check("cancel again -> 409", response.status_code == 409, response.text)

    response = client.post(
        f"{QUEUE_URL}/queues/{clinic_a}/call-next",
        params={"booking_date": booking_date},
    )
    check(
        "call next clinic A -> PAT1",
        response.status_code == 200
        and response.json()["patient_id"] == pat1
        and response.json()["status"] == "called",
        response.text,
    )

    response = client.post(
        f"{QUEUE_URL}/queues/{clinic_b}/call-next",
        params={"booking_date": booking_date},
    )
    check(
        "call next clinic B -> PAT3",
        response.status_code == 200 and response.json()["patient_id"] == pat3,
        response.text,
    )

    response = client.post(
        f"{QUEUE_URL}/queues/{clinic_a}/call-next",
        params={"booking_date": booking_date},
    )
    check("call next clinic A empty -> 404", response.status_code == 404, response.text)

    # 5. Wait for async pipeline
    run_patients = {pat1, pat2, pat3}
    expected_events = 6

    def run_notifications_ready():
        response = client.get(f"{NOTIFICATION_URL}/notifications")
        if response.status_code != 200:
            return None
        notifications = [
            item
            for item in response.json()["notifications"]
            if item["patient_id"] in run_patients
        ]
        if (
            len(notifications) == expected_events
            and all(item["status"] == "sent" for item in notifications)
        ):
            return notifications
        return None

    notifications = wait_for(run_notifications_ready) or []
    check(
        "6 notifications stored for this run",
        len(notifications) == expected_events,
        f"got {len(notifications)}",
    )
    check(
        "all notifications sent",
        all(item["status"] == "sent" for item in notifications),
        str([(item["event_type"], item["status"]) for item in notifications]),
    )
    check(
        "all notifications delivered by email channel",
        all(item["channel"] == "email" for item in notifications),
        str([(item["event_type"], item["channel"]) for item in notifications]),
    )

    types = [item["event_type"] for item in notifications]
    check(
        "event types counts",
        types.count("booking_created") == 3
        and types.count("booking_cancelled") == 1
        and types.count("patient_called") == 2,
        str(types),
    )
    check(
        "booking_created booking_id normalized",
        all(item["booking_id"] is not None for item in notifications),
    )
    check(
        "notifications include clinic names",
        all(item["clinic_name"] in ("Clinic A", "Clinic B") for item in notifications)
        and all(item["clinic_name"] in item["message"] for item in notifications),
        str([(item["event_type"], item["clinic_name"]) for item in notifications]),
    )
    check(
        "messages contain Arabic text",
        all(
            "تم" in item["message"] or "حان" in item["message"]
            for item in notifications
        ),
    )
    check(
        "no retries/DLQ used",
        all(
            item["attempts"] == 1 and item["last_error"] is None
            for item in notifications
        ),
    )

    response = client.get(
        f"{NOTIFICATION_URL}/notifications",
        params={"patient_id": pat1},
    )
    check("filter by patient", response.json()["count"] == 2, response.text)

    response = client.get(
        f"{NOTIFICATION_URL}/notifications",
        params={"clinic_id": clinic_a, "event_type": "patient_called"},
    )
    check("filter by clinic and event_type", response.json()["count"] == 1, response.text)

    response = client.get(
        f"{NOTIFICATION_URL}/notifications/{notifications[0]['id']}"
    )
    check(
        "get one notification",
        response.status_code == 200
        and response.json()["id"] == notifications[0]["id"],
    )

    response = client.get(f"{NOTIFICATION_URL}/notifications/99999")
    check("notification 404", response.status_code == 404)

    # 6. Verify real email delivery through Mailpit
    run_addresses = {f"{patient.lower()}@fieldclinic.local" for patient in run_patients}

    def run_emails():
        response = client.get(
            f"{MAILPIT_URL}/api/v1/messages",
            params={"limit": 500},
        )
        if response.status_code != 200:
            return None
        messages = response.json().get("messages", [])
        matching = []
        for message in messages:
            recipients = {
                (address.get("Address") or "").lower()
                for address in (message.get("To") or [])
            }
            if recipients & run_addresses:
                matching.append(message)
        if len(matching) >= expected_events:
            return matching
        return None

    emails = wait_for(run_emails) or []
    check(
        "mailpit received 6 emails for this run",
        len(emails) >= expected_events,
        f"got {len(emails)}",
    )

    pat1_address = f"{pat1.lower()}@fieldclinic.local"
    pat1_emails = [
        message
        for message in emails
        if pat1_address
        in {
            (address.get("Address") or "").lower()
            for address in (message.get("To") or [])
        }
    ]
    check("mailpit has email for PAT1", len(pat1_emails) == 2, f"got {len(pat1_emails)}")

    subjects = [message.get("Subject", "") for message in emails]
    check(
        "mailpit subjects include event types",
        any("booking_created" in subject for subject in subjects)
        and any("booking_cancelled" in subject for subject in subjects)
        and any("patient_called" in subject for subject in subjects),
        str(subjects),
    )

    print(f"\nALL {passed} E2E CHECKS PASSED")


if __name__ == "__main__":
    run_checks()
