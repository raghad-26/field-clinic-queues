// Queue service - developed by Raghad
import hashlib
import json
import os
import time
from datetime import date, datetime, time as dt_time

import httpx

from fastapi import FastAPI, HTTPException, Depends, Header, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, text
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from queue_service.database import SessionLocal
from queue_service.models import (
    QueueBooking,
    IdempotencyRecord,
    OutboxEvent
)


app = FastAPI(
    title="Field Clinic Queue Service",
    description="Manage patient queues for field clinics",
    version="2.0.0"
)


# Artificial latency for performance and failure testing
QUEUE_LATENCY_SECONDS = float(
    os.getenv("QUEUE_LATENCY_SECONDS", "0")
)

# Clinic Service configuration
CLINIC_SERVICE_URL = os.getenv(
    "CLINIC_SERVICE_URL",
    "http://clinic_service:8002"
)
CLINIC_SERVICE_TIMEOUT = float(
    os.getenv("CLINIC_SERVICE_TIMEOUT", "1.0")
)
CLINIC_SERVICE_MAX_ATTEMPTS = max(
    1,
    int(os.getenv("CLINIC_SERVICE_MAX_ATTEMPTS", "3"))
)
CLINIC_SERVICE_BACKOFF_SECONDS = float(
    os.getenv("CLINIC_SERVICE_BACKOFF_SECONDS", "0.1")
)
CLINIC_SERVICE_RETRY_BUDGET_SECONDS = float(
    os.getenv("CLINIC_SERVICE_RETRY_BUDGET_SECONDS", "2.0")
)


def clinic_service_get(url: str):
    """
    Call the Clinic Service with a bounded timeout and retry transient
    failures using exponential backoff. HTTP 4xx responses are not retried,
    and retries stop once the total retry budget is exhausted.
    """
    last_error = None
    last_response = None
    started_at = time.perf_counter()

    for attempt in range(CLINIC_SERVICE_MAX_ATTEMPTS):
        try:
            response = httpx.get(
                url,
                timeout=CLINIC_SERVICE_TIMEOUT
            )

            if response.status_code < 500:
                return response

            last_response = response

        except httpx.RequestError as error:
            last_error = error

        if attempt >= CLINIC_SERVICE_MAX_ATTEMPTS - 1:
            break

        if (
            time.perf_counter() - started_at
            >= CLINIC_SERVICE_RETRY_BUDGET_SECONDS
        ):
            break

        time.sleep(
            CLINIC_SERVICE_BACKOFF_SECONDS * (2 ** attempt)
        )

    if last_response is not None:
        return last_response

    raise last_error


class PatientBooking(BaseModel):
    patient_id: str = Field(min_length=1)
    clinic_id: str = Field(min_length=1)
    booking_date: date = Field(default_factory=date.today)


def create_outbox_event(db: Session, event_type: str, payload: dict):
    event = OutboxEvent(
        event_type=event_type,
        payload=payload,
        status="pending"
    )

    db.add(event)


def validate_clinic(clinic_id: str):
    """
    Validate that the clinic exists and is active
    using the Clinic Service REST API.
    """

    try:
        clinic_response = clinic_service_get(
            f"{CLINIC_SERVICE_URL}/clinics/{clinic_id}"
        )

    except httpx.RequestError:
        raise HTTPException(
            status_code=503,
            detail="Clinic Service is unavailable"
        )

    if clinic_response.status_code == 404:
        raise HTTPException(
            status_code=404,
            detail="Clinic not found"
        )

    if clinic_response.status_code != 200:
        raise HTTPException(
            status_code=503,
            detail="Unable to validate clinic with Clinic Service"
        )

    try:
        clinic_data = clinic_response.json()
    except ValueError:
        raise HTTPException(
            status_code=503,
            detail="Invalid response from Clinic Service"
        )

    if not isinstance(clinic_data, dict) or "is_active" not in clinic_data:
        raise HTTPException(
            status_code=503,
            detail="Invalid clinic information from Clinic Service"
        )

    if clinic_data["is_active"] is not True:
        raise HTTPException(
            status_code=409,
            detail="Clinic is inactive"
        )

    return clinic_data


def validate_working_hours(clinic_id: str, booking_date: date):
    """
    Validate that the clinic is open on the requested weekday using the
    Clinic Service working-hours API. For same-day bookings, also verify
    that the current time is inside the clinic working hours.
    """
    try:
        hours_response = clinic_service_get(
            f"{CLINIC_SERVICE_URL}/clinics/{clinic_id}/working-hours"
        )
    except httpx.RequestError:
        raise HTTPException(
            status_code=503,
            detail="Clinic Service is unavailable"
        )

    if hours_response.status_code == 404:
        raise HTTPException(
            status_code=404,
            detail="Clinic not found"
        )

    if hours_response.status_code != 200:
        raise HTTPException(
            status_code=503,
            detail="Unable to validate clinic working hours"
        )

    try:
        working_hours = hours_response.json()
    except ValueError:
        raise HTTPException(
            status_code=503,
            detail="Invalid response from Clinic Service"
        )

    if not isinstance(working_hours, list):
        raise HTTPException(
            status_code=503,
            detail="Invalid working hours information from Clinic Service"
        )

    weekday = booking_date.weekday()
    day_hours = next(
        (
            item
            for item in working_hours
            if isinstance(item, dict) and item.get("weekday") == weekday
        ),
        None
    )

    if day_hours is None or day_hours.get("is_closed"):
        raise HTTPException(
            status_code=409,
            detail="Clinic is closed on this day"
        )

    if booking_date == date.today():
        open_time = day_hours.get("open_time")
        close_time = day_hours.get("close_time")

        if not open_time or not close_time:
            raise HTTPException(
                status_code=409,
                detail="Clinic is closed on this day"
            )

        try:
            open_at = dt_time.fromisoformat(open_time)
            close_at = dt_time.fromisoformat(close_time)
        except (TypeError, ValueError):
            raise HTTPException(
                status_code=503,
                detail="Invalid working hours information from Clinic Service"
            )

        current_time = datetime.now().time()
        if current_time < open_at or current_time >= close_at:
            raise HTTPException(
                status_code=409,
                detail="Clinic is currently closed"
            )


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.get("/")
def home():
    return {
        "message": "Field Clinic Queue Service is running"
    }


@app.post("/queues/book", status_code=201)
def book_turn(
    booking: PatientBooking,
    response: Response,
    idempotency_key: str = Header(
        ...,
        alias="Idempotency-Key",
        min_length=1,
        max_length=255
    ),
    db: Session = Depends(get_db)
):
    idempotency_key = idempotency_key.strip()

    if not idempotency_key:
        raise HTTPException(
            status_code=400,
            detail="Idempotency-Key cannot be empty"
        )

    if booking.booking_date < date.today():
        raise HTTPException(
            status_code=400,
            detail="Booking date cannot be in the past"
        )

    request_data = {
        "patient_id": booking.patient_id,
        "clinic_id": booking.clinic_id,
        "booking_date": booking.booking_date.isoformat()
    }

    request_json = json.dumps(
        request_data,
        sort_keys=True,
        separators=(",", ":")
    )

    request_hash = hashlib.sha256(
        request_json.encode("utf-8")
    ).hexdigest()

    try:
        with db.begin():

            # Lock the idempotency key to handle concurrent retries
            db.execute(
                text(
                    "SELECT pg_advisory_xact_lock("
                    "hashtext(:lock_key)::bigint)"
                ),
                {"lock_key": f"idempotency:{idempotency_key}"}
            )

            # Check whether this request was already processed
            existing_record = db.query(
                IdempotencyRecord
            ).filter(
                IdempotencyRecord.idempotency_key == idempotency_key
            ).first()

            if existing_record:

                # Reject reuse of the same key with different data
                if existing_record.request_hash != request_hash:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "Idempotency-Key was already used "
                            "with different booking data"
                        )
                    )

                # Return the previously saved response
                result = existing_record.response_json

                # Mark this response as an idempotent replay
                response.headers["Idempotent-Replayed"] = "true"

            else:

                # Validate the clinic before creating a new booking
                clinic_data = validate_clinic(booking.clinic_id)
                validate_working_hours(
                    booking.clinic_id,
                    booking.booking_date
                )

                # Serialize bookings for the same clinic and day
                lock_key = (
                    f"booking:{booking.clinic_id}:"
                    f"{booking.booking_date}"
                )

                db.execute(
                    text(
                        "SELECT pg_advisory_xact_lock("
                        "hashtext(:lock_key)::bigint)"
                    ),
                    {"lock_key": lock_key}
                )

                # Prevent duplicate patient bookings
                existing = db.query(QueueBooking).filter(
                    QueueBooking.patient_id == booking.patient_id,
                    QueueBooking.clinic_id == booking.clinic_id,
                    QueueBooking.booking_date == booking.booking_date
                ).first()

                if existing:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "Patient already has a turn "
                            "in this clinic today"
                        )
                    )

                # Find the next available turn number
                last_turn = db.query(
                    func.max(QueueBooking.turn_number)
                ).filter(
                    QueueBooking.clinic_id == booking.clinic_id,
                    QueueBooking.booking_date == booking.booking_date
                ).scalar()

                turn_number = (last_turn or 0) + 1

                new_booking = QueueBooking(
                    patient_id=booking.patient_id,
                    clinic_id=booking.clinic_id,
                    clinic_name=clinic_data.get("name"),
                    booking_date=booking.booking_date,
                    turn_number=turn_number,
                    status="waiting"
                )

                db.add(new_booking)
                db.flush()

                result = {
                    "id": new_booking.id,
                    "patient_id": new_booking.patient_id,
                    "clinic_id": new_booking.clinic_id,
                    "clinic_name": new_booking.clinic_name,
                    "booking_date": (
                        new_booking.booking_date.isoformat()
                    ),
                    "turn_number": new_booking.turn_number,
                    "status": new_booking.status
                }

                # Save the key and response in the same transaction
                idempotency_record = IdempotencyRecord(
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                    response_json=result
                )

                db.add(idempotency_record)

                # Create booking event in the same transaction
                create_outbox_event(
                    db,
                    "booking_created",
                    result
                )

                # Mark this as a new booking
                response.headers["Idempotent-Replayed"] = "false"

        return result

    except HTTPException:
        raise

    except IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="Duplicate booking or turn number"
        )


@app.get("/queues/{clinic_id}")
def get_clinic_queue(
    clinic_id: str,
    booking_date: date = None,
    db: Session = Depends(get_db)
):
    # Apply artificial latency only when configured
    if QUEUE_LATENCY_SECONDS > 0:
        time.sleep(QUEUE_LATENCY_SECONDS)

    selected_date = booking_date or date.today()

    bookings = db.query(QueueBooking).filter(
        QueueBooking.clinic_id == clinic_id,
        QueueBooking.booking_date == selected_date
    ).order_by(
        QueueBooking.turn_number
    ).all()

    return {
        "clinic_id": clinic_id,
        "booking_date": selected_date.isoformat(),
        "queue": [
            {
                "id": item.id,
                "patient_id": item.patient_id,
                "clinic_id": item.clinic_id,
                "clinic_name": item.clinic_name,
                "booking_date": item.booking_date.isoformat(),
                "turn_number": item.turn_number,
                "status": item.status
            }
            for item in bookings
        ]
    }


@app.delete("/queues/bookings/{booking_id}")
def cancel_booking(
    booking_id: int,
    db: Session = Depends(get_db)
):
    with db.begin():
        booking = db.query(QueueBooking).filter(
            QueueBooking.id == booking_id
        ).with_for_update().first()

        if not booking:
            raise HTTPException(
                status_code=404,
                detail="Booking not found"
            )

        if booking.status != "waiting":
            raise HTTPException(
                status_code=409,
                detail="Only waiting bookings can be cancelled"
            )

        booking.status = "cancelled"

        result = {
            "message": "Booking cancelled successfully",
            "booking_id": booking.id,
            "patient_id": booking.patient_id,
            "clinic_id": booking.clinic_id,
            "clinic_name": booking.clinic_name,
            "booking_date": booking.booking_date.isoformat(),
            "turn_number": booking.turn_number,
            "status": booking.status
        }

        # Create cancellation event in the same transaction
        create_outbox_event(
            db,
            "booking_cancelled",
            result
        )

    return result


@app.post("/queues/{clinic_id}/call-next")
def call_next_patient(
    clinic_id: str,
    booking_date: date = None,
    db: Session = Depends(get_db)
):
    selected_date = booking_date or date.today()

    with db.begin():
        booking = db.query(QueueBooking).filter(
            QueueBooking.clinic_id == clinic_id,
            QueueBooking.booking_date == selected_date,
            QueueBooking.status == "waiting"
        ).order_by(
            QueueBooking.turn_number
        ).with_for_update().first()

        if not booking:
            raise HTTPException(
                status_code=404,
                detail="No waiting patients in this clinic"
            )

        booking.status = "called"

        result = {
            "message": "Patient called successfully",
            "booking_id": booking.id,
            "patient_id": booking.patient_id,
            "clinic_id": booking.clinic_id,
            "clinic_name": booking.clinic_name,
            "booking_date": booking.booking_date.isoformat(),
            "turn_number": booking.turn_number,
            "status": booking.status
        }

        # Create patient-called event in the same transaction
        create_outbox_event(
            db,
            "patient_called",
            result
        )

    return result
