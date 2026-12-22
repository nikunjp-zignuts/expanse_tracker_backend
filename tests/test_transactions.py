from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, email: str, password: str = "StrongPassword123!") -> dict[str, str]:
    client.post("/auth/register", json={"email": email, "password": password})
    resp = client.post("/auth/login", json={"email": email, "password": password})
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_transactions_requires_auth(client: TestClient) -> None:
    assert client.get("/transactions").status_code == 401
    assert (
        client.post(
            "/transactions",
            json={"amount": "10.00", "type": "expense", "transaction_date": "2026-12-01"},
        ).status_code
        == 401
    )


def test_transactions_crud_and_filters(client: TestClient) -> None:
    headers = _auth_headers(client, "tx_user@example.com")

    food_cat = client.post(
        "/categories", json={"name": "Food", "type": "expense"}, headers=headers
    ).json()
    salary_cat = client.post(
        "/categories", json={"name": "Salary", "type": "income"}, headers=headers
    ).json()

    # Create expense with category
    t1 = client.post(
        "/transactions",
        json={
            "category_id": food_cat["id"],
            "amount": "25.50",
            "type": "expense",
            "description": "Lunch",
            "transaction_date": "2026-12-05",
        },
        headers=headers,
    )
    assert t1.status_code == 201
    tx1 = t1.json()
    assert tx1["amount"] == "25.50"
    assert tx1["category"]["name"] == "Food"

    # Create income with category
    t2 = client.post(
        "/transactions",
        json={
            "category_id": salary_cat["id"],
            "amount": "3000.00",
            "type": "income",
            "description": "Monthly salary",
            "transaction_date": "2026-12-01",
        },
        headers=headers,
    )
    assert t2.status_code == 201

    # Create uncategorized expense
    t3 = client.post(
        "/transactions",
        json={
            "amount": "12.00",
            "type": "expense",
            "description": "Snack",
            "transaction_date": "2026-12-10",
        },
        headers=headers,
    )
    assert t3.status_code == 201
    assert t3.json()["category_id"] is None

    # List ordered by transaction_date desc
    all_tx = client.get("/transactions", headers=headers).json()
    assert [t["transaction_date"] for t in all_tx] == ["2026-12-10", "2026-12-05", "2026-12-01"]

    # Filter by type
    exp = client.get("/transactions?type=expense", headers=headers).json()
    assert len(exp) == 2

    # Filter by category_id
    food_tx = client.get(f"/transactions?category_id={food_cat['id']}", headers=headers).json()
    assert len(food_tx) == 1 and food_tx[0]["description"] == "Lunch"

    # Filter by date range
    mid = client.get(
        "/transactions?start_date=2026-12-02&end_date=2026-12-09", headers=headers
    ).json()
    assert len(mid) == 1 and mid[0]["id"] == tx1["id"]

    # Pagination
    page = client.get("/transactions?skip=1&limit=1", headers=headers).json()
    assert len(page) == 1 and page[0]["id"] == tx1["id"]

    # Update
    updated = client.patch(
        f"/transactions/{tx1['id']}",
        json={"amount": "30.00", "description": "Team lunch"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["amount"] == "30.00"
    assert updated.json()["description"] == "Team lunch"

    # Delete category sets category_id to NULL on existing transaction
    assert client.delete(f"/categories/{food_cat['id']}", headers=headers).status_code == 204
    refetched = client.get(f"/transactions/{tx1['id']}", headers=headers)
    assert refetched.status_code == 200
    assert refetched.json()["category_id"] is None

    # Delete transaction
    assert client.delete(f"/transactions/{tx1['id']}", headers=headers).status_code == 204
    assert client.get(f"/transactions/{tx1['id']}", headers=headers).status_code == 404


def test_transactions_validation_and_user_isolation(client: TestClient) -> None:
    user_a = _auth_headers(client, "tx_a@example.com")
    user_b = _auth_headers(client, "tx_b@example.com")

    income_cat_a = client.post(
        "/categories", json={"name": "Bonus", "type": "income"}, headers=user_a
    ).json()

    # Negative or zero amount -> 422
    assert (
        client.post(
            "/transactions",
            json={"amount": "0", "type": "expense", "transaction_date": "2026-12-01"},
            headers=user_a,
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/transactions",
            json={"amount": "-5.00", "type": "expense", "transaction_date": "2026-12-01"},
            headers=user_a,
        ).status_code
        == 422
    )

    # Category type mismatch -> 400
    mismatch = client.post(
        "/transactions",
        json={
            "category_id": income_cat_a["id"],
            "amount": "50.00",
            "type": "expense",
            "transaction_date": "2026-12-01",
        },
        headers=user_a,
    )
    assert mismatch.status_code == 400

    # User B cannot reference User A's category -> 404
    foreign_cat = client.post(
        "/transactions",
        json={
            "category_id": income_cat_a["id"],
            "amount": "50.00",
            "type": "income",
            "transaction_date": "2026-12-01",
        },
        headers=user_b,
    )
    assert foreign_cat.status_code == 404

    # User B cannot view/edit/delete User A's transaction
    tx_a = client.post(
        "/transactions",
        json={
            "category_id": income_cat_a["id"],
            "amount": "100.00",
            "type": "income",
            "transaction_date": "2026-12-01",
        },
        headers=user_a,
    ).json()
    assert client.get(f"/transactions/{tx_a['id']}", headers=user_b).status_code == 404
    assert (
        client.patch(
            f"/transactions/{tx_a['id']}", json={"amount": "1.00"}, headers=user_b
        ).status_code
        == 404
    )
    assert client.delete(f"/transactions/{tx_a['id']}", headers=user_b).status_code == 404


def test_transactions_export_csv(client: TestClient) -> None:
    # Requires auth
    assert client.get("/transactions/export").status_code == 401

    headers = _auth_headers(client, "csv_user@example.com")
    other = _auth_headers(client, "csv_other@example.com")
    food = client.post("/categories", json={"name": "Food", "type": "expense"}, headers=headers).json()

    client.post(
        "/transactions",
        json={
            "category_id": food["id"],
            "amount": "42.50",
            "type": "expense",
            "description": "=SUM(A1:A2)",
            "transaction_date": "2026-12-10",
        },
        headers=headers,
    )
    client.post(
        "/transactions",
        json={
            "amount": "100.00",
            "type": "income",
            "description": "Freelance",
            "transaction_date": "2026-12-01",
        },
        headers=headers,
    )
    # Other user's transaction must not appear in export
    client.post(
        "/transactions",
        json={"amount": "999.00", "type": "expense", "transaction_date": "2026-12-05"},
        headers=other,
    )

    resp = client.get("/transactions/export?type=expense", headers=headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert "transactions.csv" in resp.headers["content-disposition"]

    lines = resp.text.strip().splitlines()
    assert lines[0] == "id,date,type,category,amount,description"
    assert len(lines) == 2
    assert "2026-12-10,expense,Food,42.50,'=SUM(A1:A2)" in lines[1]
