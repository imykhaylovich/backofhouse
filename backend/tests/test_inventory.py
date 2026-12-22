def test_inventory_starts_empty(client, auth_headers):
    response = client.get("/inventory/", headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == []

def test_create_item(client,auth_headers):
    response=client.post("/inventory/",headers=auth_headers,json={
        "name":"1% milk",
        'category':'dairy',
        'quantity':3,
        'unit':"cases",
        'low_threshold':2
    })
    assert response.status_code == 200
    response = client.get("/inventory/", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()[0]['name'] == "1% milk"
    assert len(response.json())==1
def test_update_item(client,auth_headers):
        response=client.post("/inventory/",headers=auth_headers,json={
        "name":"1% milk",
        'category':'dairy',
        'quantity':3,
        'unit':"cases",
        'low_threshold':2
        })
        item_id=response.json()['id']
        url=f"/inventory/{item_id}"
        response = client.put(url, headers=auth_headers,json={
        "name":"1% milk",
        'category':'dairy',
        'quantity':11,
        'unit':"cases",
        'low_threshold':2
        })
        assert response.status_code == 200
        assert response.json()["quantity"] == 11

def test_delete_item(client,auth_headers):
        response=client.post("/inventory/",headers=auth_headers,json={
        "name":"1% milk",
        'category':'dairy',
        'quantity':3,
        'unit':"cases",
        'low_threshold':2
        })
        item_id=response.json()['id']
        url=f"/inventory/{item_id}"
        response = client.delete(url, headers=auth_headers)
        assert response.status_code == 200
        response = client.get("/inventory/", headers=auth_headers)
        assert response.json() == []