import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from clinic_service.main import app, get_db
from clinic_service.database import Base


# Use a separate in-memory SQLite database for tests
SQLALCHEMY_DATABASE_URL = "sqlite://"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

TestingSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


@pytest.fixture
def client():
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    test_client = TestClient(app)
    yield test_client
       

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def create_test_clinic(client):
    return client.post(
        "/clinics",
        json={
            "clinic_id": "TEST001",
            "name": "Test Clinic",
            "location": "Test Area",
            "description": "Clinic for automated testing",
        },
    )


def test_home(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["message"] == "Field Clinic Service is running"


def test_create_clinic(client):
    response = create_test_clinic(client)

    assert response.status_code == 201
    assert response.json()["clinic_id"] == "TEST001"
    assert response.json()["is_active"] is True


def test_duplicate_clinic(client):
    create_test_clinic(client)

    response = create_test_clinic(client)

    assert response.status_code == 409
    assert response.json()["detail"] == "Clinic ID already exists"


def test_get_clinic(client):
    create_test_clinic(client)

    response = client.get("/clinics/TEST001")

    assert response.status_code == 200
    assert response.json()["name"] == "Test Clinic"


def test_get_missing_clinic(client):
    response = client.get("/clinics/DOES_NOT_EXIST")

    assert response.status_code == 404
    assert response.json()["detail"] == "Clinic not found"


def test_update_clinic(client):
    create_test_clinic(client)

    response = client.patch(
        "/clinics/TEST001",
        json={"name": "Updated Test Clinic"},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Updated Test Clinic"


def test_list_clinics(client):
    create_test_clinic(client)

    response = client.get("/clinics")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["clinic_id"] == "TEST001"


def test_set_working_hours(client):
    create_test_clinic(client)

    response = client.post(
        "/clinics/TEST001/working-hours",
        json={
            "weekday": 0,
            "open_time": "09:00:00",
            "close_time": "17:00:00",
            "is_closed": False,
        },
    )

    assert response.status_code == 200
    assert response.json()["weekday"] == 0
    assert response.json()["open_time"] == "09:00:00"


def test_closed_day(client):
    create_test_clinic(client)

    response = client.post(
        "/clinics/TEST001/working-hours",
        json={
            "weekday": 1,
            "is_closed": True,
        },
    )

    assert response.status_code == 200
    assert response.json()["is_closed"] is True
    assert response.json()["open_time"] is None
    assert response.json()["close_time"] is None


def test_invalid_working_hours(client):
    create_test_clinic(client)

    response = client.post(
        "/clinics/TEST001/working-hours",
        json={
            "weekday": 2,
            "open_time": "17:00:00",
            "close_time": "09:00:00",
            "is_closed": False,
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Close time must be later than open time"
    )


def test_working_hours_without_times(client):
    create_test_clinic(client)

    response = client.post(
        "/clinics/TEST001/working-hours",
        json={
            "weekday": 3,
            "is_closed": False,
        },
    )

    assert response.status_code == 422


def test_get_working_hours(client):
    create_test_clinic(client)

    client.post(
        "/clinics/TEST001/working-hours",
        json={
            "weekday": 0,
            "open_time": "09:00:00",
            "close_time": "17:00:00",
            "is_closed": False,
        },
    )

    response = client.get("/clinics/TEST001/working-hours")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["weekday"] == 0


def test_working_hours_for_missing_clinic(client):
    response = client.get("/clinics/DOES_NOT_EXIST/working-hours")

    assert response.status_code == 404
    assert response.json()["detail"] == "Clinic not found"