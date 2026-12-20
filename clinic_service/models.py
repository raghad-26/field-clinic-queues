 
from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    Time,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    func
)
from sqlalchemy.orm import relationship

from clinic_service.database import Base


class Clinic(Base):
    __tablename__ = "clinics"

    id = Column(Integer, primary_key=True, index=True)

    clinic_id = Column(String(50), unique=True, nullable=False, index=True)

    name = Column(String(150), nullable=False)

    location = Column(String(255), nullable=False)

    description = Column(String(500), nullable=True)

    is_active = Column(Boolean, nullable=False, default=True)

    created_at = Column(
        DateTime,
        nullable=False,
        server_default=func.now()
    )

    working_hours = relationship(
        "ClinicWorkingHours",
        back_populates="clinic",
        cascade="all, delete-orphan"
    )


class ClinicWorkingHours(Base):
    __tablename__ = "clinic_working_hours"

    id = Column(Integer, primary_key=True, index=True)

    clinic_id = Column(
        String(50),
        ForeignKey("clinics.clinic_id", ondelete="CASCADE"),
        nullable=False
    )

    weekday = Column(Integer, nullable=False)

    open_time = Column(Time, nullable=True)

    close_time = Column(Time, nullable=True)

    is_closed = Column(Boolean, nullable=False, default=False)

    clinic = relationship(
        "Clinic",
        back_populates="working_hours"
    )

    __table_args__ = (
        UniqueConstraint(
            "clinic_id",
            "weekday",
            name="uq_clinic_working_day"
        ),
    )
