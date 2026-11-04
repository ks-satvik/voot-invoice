import os

os.environ["DATABASE_URL"] = "sqlite:///./test_voot.db"
os.environ["STORAGE_PROVIDER"] = "local"
os.environ["LOCAL_STORAGE_PATH"] = "./test_storage"
os.environ["AZURE_STORAGE_CONNECTION_STRING"] = ""
os.environ["SECRET_KEY"] = "test-secret-that-is-long-enough-for-tests"

import pytest
from app.core.rate_limit import reset_rate_limits
from app.db.base import Base
from app.db.session import engine
from app.main import app
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def clean_database():
    reset_rate_limits()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def register(client: TestClient, email: str = "owner@example.com", organization: str = "Acme"):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": organization,
            "email": email,
            "password": "StrongPassword123!",
            "full_name": "Test Owner",
        },
    )
    assert response.status_code == 201, response.text
    return response


@pytest.fixture
def authenticated(client):
    response = register(client)
    return client, response.json()["csrf_token"]
