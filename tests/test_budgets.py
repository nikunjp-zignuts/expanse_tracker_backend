from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, email: str, password: str = "StrongPassword123!") -> dict[str, str]:
    client.post("/auth/register", json={"email": email, "password": password})
    resp = client.post("/auth/login", json={"email": email, "password": password})
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_budgets_requires_auth(client: TestClient) -> None:
    assert client.get("/budgets").status_code == 401
    assert (
        client.post(
            "/budgets",
            json={"category_id": 1, "amount": "500.00", "month": 12, "year": 2026},
        ).status_code
        == 401
    )


def test_budgets_crud_and_spent_calculation(client: TestClient) -> None:
    headers = _auth_headers(client, "budget_user@example.com")

    food = client.post("/categories", json={"name": "Food", "type": "expense"}, headers=headers).json()
    rent = client.post("/categories", json={"name": "Rent", "type": "expense"}, headers=headers).json()
    salary = client.post("/categories", json={"name": "Salary", "type": "income"}, headers=headers).json()

    # Income category rejected -> 400
    bad_cat = client.post(
        "/budgets",
        json={"category_id": salary["id"], "amount": "1000.00", "month": 12, "year": 2026},
        headers=headers,
    )
    assert bad_cat.status_code == 400

    # Create Food budget for Dec 2026
    created = client.post(
        "/budgets",
        json={"category_id": food["id"], "amount": "500.00", "month": 12, "year": 2026},
        headers=headers,
    )
    assert created.status_code == 201
    budget = created.json()
    assert budget["amount"] == "500.00"
    assert budget["spent"] == "0.00"
    assert budget["remaining"] == "500.00"
    assert budget["percent_used"] == 0.0
    assert budget["category"]["name"] == "Food"

    # Duplicate (category, month, year) -> 409
    dup = client.post(
        "/budgets",
        json={"category_id": food["id"], "amount": "600.00", "month": 12, "year": 2026},
        headers=headers,
    )
    assert dup.status_code == 409

    # Different month is allowed
    nov_budget = client.post(
        "/budgets",
        json={"category_id": food["id"], "amount": "400.00", "month": 11, "year": 2026},
        headers=headers,
    )
    assert nov_budget.status_code == 201

    # Add Food expenses in Dec 2026 and Nov 2026
    client.post(
        "/transactions",
        json={"category_id": food["id"], "amount": "125.00", "type": "expense", "transaction_date": "2026-12-03"},
        headers=headers,
    )
    client.post(
        "/transactions",
        json={"category_id": food["id"], "amount": "75.00", "type": "expense", "transaction_date": "2026-12-20"},
        headers=headers,
    )
    client.post(
        "/transactions",
        json={"category_id": food["id"], "amount": "50.00", "type": "expense", "transaction_date": "2026-11-15"},
        headers=headers,
    )
    # Different category should not affect Food budget
    client.post(
        "/transactions",
        json={"category_id": rent["id"], "amount": "1200.00", "type": "expense", "transaction_date": "2026-12-01"},
        headers=headers,
    )

    # Fetch single budget verifies live spent/remaining/percent_used
    fetched = client.get(f"/budgets/{budget['id']}", headers=headers)
    assert fetched.status_code == 200
    b = fetched.json()
    assert b["spent"] == "200.00"
    assert b["remaining"] == "300.00"
    assert b["percent_used"] == 40.0

    # Filter list by month & year
    dec_list = client.get("/budgets?month=12&year=2026", headers=headers).json()
    assert len(dec_list) == 1
    assert dec_list[0]["spent"] == "200.00"

    # Update budget amount -> recalculates remaining & percent_used
    updated = client.patch(
        f"/budgets/{budget['id']}",
        json={"amount": "250.00"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["remaining"] == "50.00"
    assert updated.json()["percent_used"] == 80.0

    # Delete budget
    assert client.delete(f"/budgets/{budget['id']}", headers=headers).status_code == 204
    assert client.get(f"/budgets/{budget['id']}", headers=headers).status_code == 404


def test_budgets_user_isolation(client: TestClient) -> None:
    user_a = _auth_headers(client, "budget_a@example.com")
    user_b = _auth_headers(client, "budget_b@example.com")

    food_a = client.post("/categories", json={"name": "Food", "type": "expense"}, headers=user_a).json()
    budget_a = client.post(
        "/budgets",
        json={"category_id": food_a["id"], "amount": "300.00", "month": 12, "year": 2026},
        headers=user_a,
    ).json()

    # User B cannot use User A's category or see/edit/delete User A's budget
    assert (
        client.post(
            "/budgets",
            json={"category_id": food_a["id"], "amount": "100.00", "month": 12, "year": 2026},
            headers=user_b,
        ).status_code
        == 404
    )
    assert client.get("/budgets", headers=user_b).json() == []
    assert client.get(f"/budgets/{budget_a['id']}", headers=user_b).status_code == 404
    assert (
        client.patch(f"/budgets/{budget_a['id']}", json={"amount": "10.00"}, headers=user_b).status_code
        == 404
    )
    assert client.delete(f"/budgets/{budget_a['id']}", headers=user_b).status_code == 404
