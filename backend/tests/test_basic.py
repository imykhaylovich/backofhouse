def test_root_works(client):
    response = client.get("/")
    assert response.status_code == 200