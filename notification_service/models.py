from sqlalchemy import (
    Column,
    Integer,
    String,
    Date,
    DateTime,
    Text,
    func
)

from notification_service.database import Base


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)

    # One notification per outbox event, protects against duplicate deliveries
    event_id = Column(Integer, unique=True, nullable=False, index=True)
    event_type = Column(String(100), nullable=False)

    booking_id = Column(Integer, nullable=True)
    patient_id = Column(String(100), nullable=False)
    clinic_id = Column(String(100), nullable=False)
    clinic_name = Column(String(150), nullable=True)
    booking_date = Column(Date, nullable=True)
    turn_number = Column(Integer, nullable=True)

    channel = Column(String(50), nullable=False, default="console")
    message = Column(Text, nullable=False)

    # pending -> sent | failed | dead_lettered
    status = Column(String(20), nullable=False, default="pending")
    attempts = Column(Integer, nullable=False, default=0)
    last_error = Column(Text, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )
    sent_at = Column(DateTime(timezone=True), nullable=True)
