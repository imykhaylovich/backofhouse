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


def test_orgs_cant_see_each_other(client,auth_headers):
        response=client.post("/inventory/",headers=auth_headers,json={
        "name":"1% milk",
        'category':'dairy',
        'quantity':3,
        'unit':"cases",
        'low_threshold':2
        })
        item_id_org1=response.json()['id']
        response2 = client.post("/auth/register", json={
                "org_data": {
                    "name": "Marigold2 Cafe",
                    "type": "cafe",
                    "email": "cafe2@test.com",
                },
                "user_data": {
                    "name": "Ivan",
                    "email": "ivan2@test.com",
                    "password": "secret123",
                    "org_id": 0,
                },
            })
        token_b=response2.json()['access_token']
        headers_b ={"Authorization": "Bearer " + token_b}
        response2 = client.get("/inventory/", headers=headers_b)
        assert response2.json() == []
        url=f"/inventory/{item_id_org1}"
        response4=client.delete(url, headers=headers_b)
        assert response4.status_code==404
        response5 = client.get("/inventory/", headers=auth_headers)
        assert len(response5.json()) == 1

