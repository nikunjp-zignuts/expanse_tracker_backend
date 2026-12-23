from datetime import timedelta

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import ALGORITHM, create_access_token, verify_password
from app.models.user import User


def test_full_auth_flow(client: TestClient, db_session: Session) -> None:
    # 1. Register
    register_payload = {
        "email": "Alice@Example.com",
        "password": "StrongPassword123!",
        "full_name": "Alice Smith",
    }
    reg_resp = client.post("/auth/register", json=register_payload)
    assert reg_resp.status_code == 201
    user_data = reg_resp.json()
    assert user_data["email"] == "alice@example.com"
    assert user_data["full_name"] == "Alice Smith"
    assert user_data["is_active"] is True
    assert "id" in user_data
    assert "hashed_password" not in user_data
    assert "password" not in user_data

    # Confirm password is stored hashed in the database
    db_user = db_session.scalar(select(User).where(User.email == "alice@example.com"))
    assert db_user is not None
    assert db_user.hashed_password != "StrongPassword123!"
    assert verify_password("StrongPassword123!", db_user.hashed_password)

    # 2. Login
    login_resp = client.post(
        "/auth/login",
        json={"email": "ALICE@example.com", "password": "StrongPassword123!"},
    )
    assert login_resp.status_code == 200
    token_data = login_resp.json()
    assert token_data["token_type"] == "bearer"
    token = token_data["access_token"]
    assert isinstance(token, str) and len(token) > 0

    # 3. Access protected /auth/me endpoint
    me_resp = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    me_data = me_resp.json()
    assert me_data["id"] == user_data["id"]
    assert me_data["email"] == "alice@example.com"
    assert "hashed_password" not in me_data


def test_register_duplicate_email_conflict(client: TestClient) -> None:
    payload = {"email": "bob@example.com", "password": "StrongPassword123!"}
    first = client.post("/auth/register", json=payload)
    assert first.status_code == 201

    duplicate = client.post(
        "/auth/register",
        json={"email": "BOB@example.com", "password": "AnotherPassword456!"},
    )
    assert duplicate.status_code == 409
    assert "already exists" in duplicate.json()["detail"].lower()


def test_register_validation_errors(client: TestClient) -> None:
    bad_email = client.post(
        "/auth/register",
        json={"email": "not-an-email", "password": "StrongPassword123!"},
    )
    assert bad_email.status_code == 422

    short_password = client.post(
        "/auth/register",
        json={"email": "short@example.com", "password": "123"},
    )
    assert short_password.status_code == 422


def test_login_invalid_credentials(client: TestClient) -> None:
    client.post(
        "/auth/register",
        json={"email": "carol@example.com", "password": "StrongPassword123!"},
    )

    wrong_password = client.post(
        "/auth/login",
        json={"email": "carol@example.com", "password": "WrongPassword!"},
    )
    assert wrong_password.status_code == 401

    unknown_user = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "StrongPassword123!"},
    )
    assert unknown_user.status_code == 401


def test_login_inactive_user_rejected(client: TestClient, db_session: Session) -> None:
    reg = client.post(
        "/auth/register",
        json={"email": "dave@example.com", "password": "StrongPassword123!"},
    )
    user_id = reg.json()["id"]
    user = db_session.get(User, user_id)
    assert user is not None
    user.is_active = False
    db_session.commit()

    resp = client.post(
        "/auth/login",
        json={"email": "dave@example.com", "password": "StrongPassword123!"},
    )
    assert resp.status_code == 401


def test_me_unauthorized_cases(client: TestClient, db_session: Session) -> None:
    # Missing Authorization header
    assert client.get("/auth/me").status_code == 401

    # Malformed token
    assert (
        client.get("/auth/me", headers={"Authorization": "Bearer not-a-jwt"}).status_code
        == 401
    )

    # Token signed with wrong secret
    forged = jwt.encode({"sub": "1"}, "wrong-secret", algorithm=ALGORITHM)
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code
        == 401
    )

    # Expired token
    reg = client.post(
        "/auth/register",
        json={"email": "eve@example.com", "password": "StrongPassword123!"},
    )
    user_id = reg.json()["id"]
    expired = create_access_token(subject=user_id, expires_delta=timedelta(seconds=-10))
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code
        == 401
    )

    # Token for non-existent user
    ghost_token = create_access_token(subject=999999)
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {ghost_token}"}).status_code
        == 401
    )

    # Token for deactivated user
    valid_token = create_access_token(subject=user_id)
    user = db_session.get(User, user_id)
    assert user is not None
    user.is_active = False
    db_session.commit()
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {valid_token}"}).status_code
        == 401
    )


def test_logout_revokes_token(client: TestClient) -> None:
    # Missing token -> 401
    assert client.post("/auth/logout").status_code == 401

    # Register & login
    client.post(
        "/auth/register",
        json={"email": "logout@example.com", "password": "StrongPassword123!"},
    )
    login_resp = client.post(
        "/auth/login",
        json={"email": "logout@example.com", "password": "StrongPassword123!"},
    )
    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Token works before logout
    assert client.get("/auth/me", headers=headers).status_code == 200

    # Logout revokes the token
    logout_resp = client.post("/auth/logout", headers=headers)
    assert logout_resp.status_code == 200
    assert logout_resp.json() == {"message": "Logged out successfully"}

    # Revoked token is rejected on /auth/me and /auth/logout
    assert client.get("/auth/me", headers=headers).status_code == 401
    assert client.post("/auth/logout", headers=headers).status_code == 401

    # Logging in again issues a fresh working token
    fresh_login = client.post(
        "/auth/login",
        json={"email": "logout@example.com", "password": "StrongPassword123!"},
    )
    fresh_token = fresh_login.json()["access_token"]
    assert fresh_token != token
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {fresh_token}"}).status_code
        == 200
    )
