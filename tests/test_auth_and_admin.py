"""End-to-end tests for auth + admin flows."""
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.roles import UserRole
from app.services import user_service


@pytest.mark.asyncio
async def test_register_and_login(client):
    # Register a student
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "student@test.com",
            "password": "student_pass_123",
            "full_name": "Иван Иванов",
            "role": "student",
            "grade": "9А",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["email"] == "student@test.com"
    assert data["role"] == "student"
    assert data["profile"]["full_name"] == "Иван Иванов"
    assert data["profile"]["grade"] == "9А"

    # Login with same credentials
    resp = await client.post(
        "/api/v1/auth/login",
        data={"username": "student@test.com", "password": "student_pass_123"},
    )
    assert resp.status_code == 200, resp.text
    tokens = resp.json()
    assert "access_token" in tokens
    assert "refresh_token" in tokens

    # /me works with the token
    resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert resp.status_code == 200
    assert resp.json()["email"] == "student@test.com"


@pytest.mark.asyncio
async def test_cannot_self_register_as_admin(client):
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "evil@test.com",
            "password": "password_long",
            "full_name": "Bad Actor",
            "role": "superadmin",
        },
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_login_with_wrong_password(client):
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "u@test.com",
            "password": "correct_password",
            "full_name": "User",
            "role": "student",
        },
    )
    resp = await client.post(
        "/api/v1/auth/login",
        data={"username": "u@test.com", "password": "wrong_password"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_admin_creates_user(client, db_session: AsyncSession):
    # Seed a superadmin directly
    await user_service.create_user(
        db_session,
        email="super@test.com",
        password="superpass123",
        full_name="Super Admin",
        role=UserRole.SUPERADMIN,
    )

    login = await client.post(
        "/api/v1/auth/login",
        data={"username": "super@test.com", "password": "superpass123"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Superadmin creates a teacher
    resp = await client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "email": "teacher@test.com",
            "password": "teacher_pass_1",
            "full_name": "Мария Петрова",
            "role": "teacher",
            "subject": "Математика",
            "is_active": True,
        },
    )
    assert resp.status_code == 201, resp.text
    created = resp.json()
    assert created["role"] == "teacher"
    assert created["profile"]["subject"] == "Математика"

    # List users
    resp = await client.get("/api/v1/admin/users", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["total"] >= 2


@pytest.mark.asyncio
async def test_deputy_cannot_create_superadmin(client, db_session: AsyncSession):
    await user_service.create_user(
        db_session,
        email="deputy@test.com",
        password="deputy_pass_1",
        full_name="Deputy",
        role=UserRole.DEPUTY_ADMIN,
    )
    login = await client.post(
        "/api/v1/auth/login",
        data={"username": "deputy@test.com", "password": "deputy_pass_1"},
    )
    token = login.json()["access_token"]

    resp = await client.post(
        "/api/v1/admin/users",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "email": "newsuper@test.com",
            "password": "pw_very_long",
            "full_name": "New Super",
            "role": "superadmin",
        },
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_superadmin_grants_permissions_to_admin(client, db_session: AsyncSession):
    await user_service.create_user(
        db_session,
        email="super2@test.com",
        password="superpw_123",
        full_name="Super",
        role=UserRole.SUPERADMIN,
    )
    admin = await user_service.create_user(
        db_session,
        email="admin@test.com",
        password="adminpw_1",
        full_name="Admin",
        role=UserRole.ADMIN,
    )

    login = await client.post(
        "/api/v1/auth/login",
        data={"username": "super2@test.com", "password": "superpw_123"},
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    resp = await client.put(
        f"/api/v1/admin/users/{admin.id}/permissions",
        headers=headers,
        json={"permissions": ["view_users", "create_users", "edit_users"]},
    )
    assert resp.status_code == 200
    granted = resp.json()
    assert "create_users" in granted
    assert "edit_users" in granted
