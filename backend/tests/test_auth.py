import pytest
def test_register_works(client):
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
    assert response.status_code == 200
    assert "access_token" in response.json()

def test_dublicate(client):
    response1 = client.post("/auth/register", json={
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
    response2 = client.post("/auth/register", json={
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
        
    assert response1.status_code == 200
    assert "access_token" in response1.json()
    assert response2.status_code == 400
    assert "access_token" not in response2.json()

def test_correct_password(client):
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
        response2 = client.post("/auth/login", json={
              "email": "ivan@test.com",
              "password": "secret123"})
        assert response2.status_code == 200
def test_wrong_password(client):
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
        response2 = client.post("/auth/login", json={
              "email": "ivan@test.com",
              "password": "secret124"})
        assert response2.status_code == 401
def test_wrong_email(client):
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
        response2 = client.post("/auth/login", json={
              "email": "ivan1@test.com",
              "password": "secret123"})
        assert response2.status_code == 401

@pytest.mark.xfail(reason="a duplicate user " \
"email crashes register (500) instead of returning 400.")

def test_two_emails(client): #fail
        response = client.post("/auth/register", json={
        "org_data": {
            "name": "Marigold Cafe",
            "type": "cafe",
            "email": "cafe1@test.com",
        },
        "user_data": {
            "name": "Ivan",
            "email": "ivan@test.com",
            "password": "secret123",
            "org_id": 0,
        },
        })
        response2 = client.post("/auth/register", json={
                "org_data": {
                    "name": "Marigold Cafe",
                    "type": "cafe",
                    "email": "cafe2@test.com",
                },
                "user_data": {
                    "name": "Ivan",
                    "email": "ivan@test.com",
                    "password": "secret125",
                    "org_id": 0,
                },
                })
        assert response.status_code == 200
        assert response2.status_code == 400