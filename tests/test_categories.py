from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, email: str, password: str = "StrongPassword123!") -> dict[str, str]:
    client.post("/auth/register", json={"email": email, "password": password})
    resp = client.post("/auth/login", json={"email": email, "password": password})
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_categories_requires_auth(client: TestClient) -> None:
    assert client.get("/categories").status_code == 401
    assert client.post("/categories", json={"name": "Food", "type": "expense"}).status_code == 401


def test_categories_crud_and_filtering(client: TestClient) -> None:
    headers = _auth_headers(client, "cat_user@example.com")

    # Create
    c1 = client.post("/categories", json={"name": "  Food  ", "type": "expense"}, headers=headers)
    assert c1.status_code == 201
    cat_food = c1.json()
    assert cat_food["name"] == "Food"
    assert cat_food["type"] == "expense"

    c2 = client.post("/categories", json={"name": "Salary", "type": "income"}, headers=headers)
    assert c2.status_code == 201

    # Same name with different type is allowed
    c3 = client.post("/categories", json={"name": "Other", "type": "expense"}, headers=headers)
    c4 = client.post("/categories", json={"name": "Other", "type": "income"}, headers=headers)
    assert c3.status_code == 201 and c4.status_code == 201

    # Duplicate name + type -> 409
    dup = client.post("/categories", json={"name": "Food", "type": "expense"}, headers=headers)
    assert dup.status_code == 409

    # List & filter
    all_cats = client.get("/categories", headers=headers)
    assert all_cats.status_code == 200
    assert len(all_cats.json()) == 4

    expenses_only = client.get("/categories?type=expense", headers=headers)
    assert len(expenses_only.json()) == 2
    assert all(c["type"] == "expense" for c in expenses_only.json())

    # Get by id
    fetched = client.get(f"/categories/{cat_food['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Food"

    # Update
    updated = client.patch(
        f"/categories/{cat_food['id']}",
        json={"name": "Groceries"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Groceries"

    # Update to duplicate name/type -> 409
    conflict = client.patch(
        f"/categories/{cat_food['id']}",
        json={"name": "Other"},
        headers=headers,
    )
    assert conflict.status_code == 409

    # Delete
    deleted = client.delete(f"/categories/{cat_food['id']}", headers=headers)
    assert deleted.status_code == 204
    assert client.get(f"/categories/{cat_food['id']}", headers=headers).status_code == 404


def test_categories_user_isolation(client: TestClient) -> None:
    user_a = _auth_headers(client, "cat_a@example.com")
    user_b = _auth_headers(client, "cat_b@example.com")

    created = client.post("/categories", json={"name": "Rent", "type": "expense"}, headers=user_a)
    cat_id = created.json()["id"]

    # User B cannot see, edit, or delete User A's category
    assert client.get("/categories", headers=user_b).json() == []
    assert client.get(f"/categories/{cat_id}", headers=user_b).status_code == 404
    assert (
        client.patch(f"/categories/{cat_id}", json={"name": "Hacked"}, headers=user_b).status_code
        == 404
    )
    assert client.delete(f"/categories/{cat_id}", headers=user_b).status_code == 404
