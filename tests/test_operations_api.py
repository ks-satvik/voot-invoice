import uuid

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import Role, User


def test_vendor_gl_settings_and_team_are_organization_scoped(authenticated):
    client, csrf = authenticated
    headers = {"X-CSRF-Token": csrf}

    vendor = client.post(
        "/api/v1/vendors",
        headers=headers,
        json={"name": "Northwind Supplies", "is_active": True},
    )
    assert vendor.status_code == 201
    assert vendor.json()["invoice_count"] == 0
    assert client.get("/api/v1/vendors").json()[0]["name"] == "Northwind Supplies"

    account = client.post(
        "/api/v1/gl-accounts",
        headers=headers,
        json={
            "code": "6100",
            "name": "Office Supplies",
            "description": "Office consumables",
            "keywords": ["office"],
            "is_active": True,
        },
    )
    assert account.status_code == 201
    assert client.get("/api/v1/gl-accounts").json()[0]["code"] == "6100"

    me = client.get("/api/v1/auth/me").json()
    with SessionLocal() as db:
        reviewer = User(
            organization_id=uuid.UUID(me["organization_id"]),
            email="reviewer@example.com",
            full_name="Review User",
            password_hash=hash_password("StrongPassword123!"),
            role=Role.REVIEWER,
        )
        db.add(reviewer)
        db.commit()

    team = client.get("/api/v1/team")
    assert team.status_code == 200
    assert {member["role"] for member in team.json()} == {"ADMIN", "REVIEWER"}
    settings = client.get("/api/v1/workspace-settings")
    assert settings.status_code == 200
    assert settings.json()["extraction"]["mode"] == "DEMO_FIXTURE"


def test_final_administrator_cannot_be_demoted(authenticated):
    client, csrf = authenticated
    me = client.get("/api/v1/auth/me").json()
    response = client.patch(
        f"/api/v1/team/{me['id']}/role",
        headers={"X-CSRF-Token": csrf},
        json={"role": "REVIEWER"},
    )
    assert response.status_code == 409


def test_user_creates_credentials_and_admin_approves_workspace_access(authenticated):
    client, csrf = authenticated
    workspace_id = client.get("/api/v1/auth/me").json()["organization_id"]
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})

    response = client.post(
        "/api/v1/auth/join-requests",
        json={
            "workspace_id": workspace_id,
            "full_name": "Jordan Reviewer",
            "email": "jordan@example.com",
            "password": "SecureInitial123!",
        },
    )
    assert response.status_code == 202

    duplicate = client.post(
        "/api/v1/auth/join-requests",
        json={
            "workspace_id": workspace_id,
            "full_name": "Duplicate User",
            "email": "jordan@example.com",
            "password": "SecureInitial123!",
        },
    )
    assert duplicate.status_code == 409

    pending_login = client.post(
        "/api/v1/auth/login",
        json={"email": "jordan@example.com", "password": "SecureInitial123!"},
    )
    assert pending_login.status_code == 401

    owner_login = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@example.com", "password": "StrongPassword123!"},
    )
    owner_csrf = owner_login.json()["csrf_token"]
    requests = client.get("/api/v1/team/join-requests?search=jordan")
    assert requests.status_code == 200
    assert len(requests.json()) == 1
    request_id = requests.json()[0]["id"]
    approval = client.post(
        f"/api/v1/team/join-requests/{request_id}/approve",
        headers={"X-CSRF-Token": owner_csrf},
        json={"role": "REVIEWER"},
    )
    assert approval.status_code == 201
    assert approval.json()["role"] == "REVIEWER"
    assert "password" not in approval.json()

    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": owner_csrf})
    member_login = client.post(
        "/api/v1/auth/login",
        json={"email": "jordan@example.com", "password": "SecureInitial123!"},
    )
    assert member_login.status_code == 200
    assert member_login.json()["user"]["full_name"] == "Jordan Reviewer"
    assert member_login.json()["user"]["role"] == "REVIEWER"

    forbidden = client.get("/api/v1/team")
    assert forbidden.status_code == 403
