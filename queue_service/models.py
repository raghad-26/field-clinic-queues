// Queue service - developed by Raghad
from sqlalchemy import (
    Column,
    Integer,
    String,
    Date,
    DateTime,
    UniqueConstraint,
    JSON,
    func
)

from queue_service.database import Base


class QueueBooking(Base):
    __tablename__ = "queue_bookings"

    id = Column(Integer, primary_key=True, index=True)

    patient_id = Column(String, nullable=False)
    clinic_id = Column(String, nullable=False)
    clinic_name = Column(String(150), nullable=True)

    booking_date = Column(Date, nullable=False)

    turn_number = Column(Integer, nullable=False)
    status = Column(String, nullable=False, default="waiting")

    __table_args__ = (
        UniqueConstraint(
            "clinic_id",
            "booking_date",
            "turn_number",
            name="uq_clinic_daily_turn"
        ),
        UniqueConstraint(
            "patient_id",
            "clinic_id",
            "booking_date",
            name="uq_patient_clinic_daily"
        ),
    )


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"

    id = Column(Integer, primary_key=True, index=True)

    idempotency_key = Column(String(255), unique=True, nullable=False)

    request_hash = Column(String(64), nullable=False)

    response_json = Column(JSON, nullable=False)

    created_at = Column(
        DateTime,
        nullable=False,
        server_default=func.now()
    )

class OutboxEvent(Base):
    __tablename__ = "outbox_events"

    id = Column(Integer, primary_key=True, index=True)

    event_type = Column(String(100), nullable=False)

    payload = Column(JSON, nullable=False)

    status = Column(
        String(20),
        nullable=False,
        default="pending"
    )

    attempts = Column(Integer, nullable=False, default=0)

    created_at = Column(
        DateTime,
        nullable=False,
        server_default=func.now()
    )

    published_at = Column(DateTime, nullable=True)

