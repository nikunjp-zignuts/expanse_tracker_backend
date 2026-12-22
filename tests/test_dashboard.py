from datetime import date

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, email: str, password: str = "StrongPassword123!") -> dict[str, str]:
    client.post("/auth/register", json={"email": email, "password": password})
    resp = client.post("/auth/login", json={"email": email, "password": password})
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_dashboard_requires_auth(client: TestClient) -> None:
    assert client.get("/dashboard/summary").status_code == 401
    assert client.get("/dashboard/trends").status_code == 401


def test_dashboard_summary_and_breakdown(client: TestClient) -> None:
    headers = _auth_headers(client, "dash_user@example.com")
    other = _auth_headers(client, "dash_other@example.com")

    food = client.post("/categories", json={"name": "Food", "type": "expense"}, headers=headers).json()
    rent = client.post("/categories", json={"name": "Rent", "type": "expense"}, headers=headers).json()
    salary = client.post("/categories", json={"name": "Salary", "type": "income"}, headers=headers).json()

    # Dec 2026 transactions for main user
    client.post(
        "/transactions",
        json={"category_id": salary["id"], "amount": "5000.00", "type": "income", "transaction_date": "2026-12-01"},
        headers=headers,
    )
    client.post(
        "/transactions",
        json={"category_id": rent["id"], "amount": "1500.00", "type": "expense", "transaction_date": "2026-12-02"},
        headers=headers,
    )
    client.post(
        "/transactions",
        json={"category_id": food["id"], "amount": "400.00", "type": "expense", "transaction_date": "2026-12-10"},
        headers=headers,
    )
    # Uncategorized expense
    client.post(
        "/transactions",
        json={"amount": "100.00", "type": "expense", "transaction_date": "2026-12-15"},
        headers=headers,
    )
    # Different month (should be excluded from Dec 2026 summary)
    client.post(
        "/transactions",
        json={"category_id": food["id"], "amount": "999.00", "type": "expense", "transaction_date": "2026-11-15"},
        headers=headers,
    )
    # Another user's transaction (should never leak)
    client.post(
        "/transactions",
        json={"amount": "7777.00", "type": "income", "transaction_date": "2026-12-05"},
        headers=other,
    )

    resp = client.get("/dashboard/summary?month=12&year=2026", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["month"] == 12
    assert data["year"] == 2026
    assert data["total_income"] == "5000.00"
    assert data["total_expense"] == "2000.00"
    assert data["net_balance"] == "3000.00"

    breakdown = data["expense_by_category"]
    assert len(breakdown) == 3
    assert breakdown[0]["category_name"] == "Rent"
    assert breakdown[0]["total"] == "1500.00"
    assert breakdown[0]["percentage"] == 75.0
    assert breakdown[1]["category_name"] == "Food"
    assert breakdown[1]["total"] == "400.00"
    assert breakdown[1]["percentage"] == 20.0
    assert breakdown[2]["category_id"] is None
    assert breakdown[2]["category_name"] == "Uncategorized"
    assert breakdown[2]["total"] == "100.00"
    assert breakdown[2]["percentage"] == 5.0


def test_dashboard_trends(client: TestClient) -> None:
    headers = _auth_headers(client, "trend_user@example.com")
    today = date.today()
    prev_month = today.month - 1 if today.month > 1 else 12
    prev_year = today.year if today.month > 1 else today.year - 1

    client.post(
        "/transactions",
        json={"amount": "2000.00", "type": "income", "transaction_date": f"{today.year}-{today.month:02d}-05"},
        headers=headers,
    )
    client.post(
        "/transactions",
        json={"amount": "500.00", "type": "expense", "transaction_date": f"{today.year}-{today.month:02d}-10"},
        headers=headers,
    )
    client.post(
        "/transactions",
        json={"amount": "800.00", "type": "expense", "transaction_date": f"{prev_year}-{prev_month:02d}-12"},
        headers=headers,
    )

    resp = client.get("/dashboard/trends?months=3", headers=headers)
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 3

    # Last item is the current month
    current = items[-1]
    assert current["year"] == today.year
    assert current["month"] == today.month
    assert current["total_income"] == "2000.00"
    assert current["total_expense"] == "500.00"
    assert current["net_balance"] == "1500.00"

    # Second-to-last item is the previous month
    previous = items[-2]
    assert previous["year"] == prev_year
    assert previous["month"] == prev_month
    assert previous["total_income"] == "0.00"
    assert previous["total_expense"] == "800.00"
    assert previous["net_balance"] == "-800.00"

    # Oldest month has zeroed totals
    oldest = items[0]
    assert oldest["total_income"] == "0.00"
    assert oldest["total_expense"] == "0.00"
    assert oldest["net_balance"] == "0.00"
