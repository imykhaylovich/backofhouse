import os
os.environ["DB_URL"] = "sqlite:///./test.db"
os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("JWT_ALGORITHM", "HS256")
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")

import pytest
from fastapi.testclient import TestClient
from main import app
from database import Base, engine


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture
def client():
    return TestClient(app)

@pytest.fixture
def auth_headers(client):
    response = client.post("/auth/register", json={
            "org_data": {
                "name": "Marigold Cafe",
                "type": "cafe",
                "email": "cafe@test.com",
            },
            "user_data": {
                "name": "Ivan",
                "email": "ivan@test.com",
                "password": "secret123",
                "org_id": 0,
            },
        })
    token = response.json()["access_token"]
    return {"Authorization": "Bearer " + token}