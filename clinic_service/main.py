 
from fastapi import FastAPI, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from clinic_service.database import Base, engine, SessionLocal
from clinic_service import models, schemas


app = FastAPI(
    title="Field Clinic Service",
    description="Manage clinic information and working hours",
    version="1.0.0"
)


@app.on_event("startup")
def create_tables():
    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@app.get("/")
def home():
    return {"message": "Field Clinic Service is running"}


@app.post(
    "/clinics",
    response_model=schemas.ClinicResponse,
    status_code=status.HTTP_201_CREATED
)
def create_clinic(
    clinic: schemas.ClinicCreate,
    db: Session = Depends(get_db)
):
    existing = db.query(models.Clinic).filter(
        models.Clinic.clinic_id == clinic.clinic_id
    ).first()

    if existing:
        raise HTTPException(
            status_code=409,
            detail="Clinic ID already exists"
        )

    new_clinic = models.Clinic(**clinic.model_dump())

    db.add(new_clinic)
    db.commit()
    db.refresh(new_clinic)

    return new_clinic


@app.get("/clinics", response_model=list[schemas.ClinicResponse])
def get_clinics(
    active_only: bool = False,
    db: Session = Depends(get_db)
):
    query = db.query(models.Clinic)

    if active_only:
        query = query.filter(models.Clinic.is_active == True)

    return query.all()


@app.get(
    "/clinics/{clinic_id}",
    response_model=schemas.ClinicResponse
)
def get_clinic(
    clinic_id: str,
    db: Session = Depends(get_db)
):
    clinic = db.query(models.Clinic).filter(
        models.Clinic.clinic_id == clinic_id
    ).first()

    if not clinic:
        raise HTTPException(status_code=404, detail="Clinic not found")

    return clinic


@app.patch(
    "/clinics/{clinic_id}",
    response_model=schemas.ClinicResponse
)
def update_clinic(
    clinic_id: str,
    clinic_data: schemas.ClinicUpdate,
    db: Session = Depends(get_db)
):
    clinic = db.query(models.Clinic).filter(
        models.Clinic.clinic_id == clinic_id
    ).first()

    if not clinic:
        raise HTTPException(status_code=404, detail="Clinic not found")

    updates = clinic_data.model_dump(exclude_unset=True)

    for field, value in updates.items():
        setattr(clinic, field, value)

    db.commit()
    db.refresh(clinic)

    return clinic


@app.post(
    "/clinics/{clinic_id}/working-hours",
    response_model=schemas.WorkingHoursResponse
)
def set_working_hours(
    clinic_id: str,
    hours: schemas.WorkingHoursCreate,
    db: Session = Depends(get_db)
):
    clinic = db.query(models.Clinic).filter(
        models.Clinic.clinic_id == clinic_id
    ).first()

    if not clinic:
        raise HTTPException(status_code=404, detail="Clinic not found")

    if hours.is_closed:
        open_time = None
        close_time = None
    else:
        if hours.open_time is None or hours.close_time is None:
            raise HTTPException(
                status_code=422,
                detail="Open time and close time are required for an open day"
            )

        if hours.close_time <= hours.open_time:
            raise HTTPException(
                status_code=422,
                detail="Close time must be later than open time"
            )

        open_time = hours.open_time
        close_time = hours.close_time

    existing = db.query(models.ClinicWorkingHours).filter(
        models.ClinicWorkingHours.clinic_id == clinic_id,
        models.ClinicWorkingHours.weekday == hours.weekday
    ).first()

    if existing:
        existing.open_time = open_time
        existing.close_time = close_time
        existing.is_closed = hours.is_closed
        working_hours = existing
    else:
        working_hours = models.ClinicWorkingHours(
            clinic_id=clinic_id,
            weekday=hours.weekday,
            open_time=open_time,
            close_time=close_time,
            is_closed=hours.is_closed
        )
        db.add(working_hours)

    db.commit()
    db.refresh(working_hours)

    return working_hours


@app.get(
    "/clinics/{clinic_id}/working-hours",
    response_model=list[schemas.WorkingHoursResponse]
)
def get_working_hours(
    clinic_id: str,
    db: Session = Depends(get_db)
):
    clinic = db.query(models.Clinic).filter(
        models.Clinic.clinic_id == clinic_id
    ).first()

    if not clinic:
        raise HTTPException(status_code=404, detail="Clinic not found")

    return db.query(models.ClinicWorkingHours).filter(
        models.ClinicWorkingHours.clinic_id == clinic_id
    ).order_by(models.ClinicWorkingHours.weekday).all()
