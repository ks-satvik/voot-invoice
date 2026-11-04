from conftest import register


def test_register_login_and_logout_are_cookie_protected(client):
    result = register(client)
    assert result.json()["user"]["role"] == "ADMIN"
    assert result.cookies.get("voot_session")
    assert client.get("/api/v1/auth/me").status_code == 200
    assert client.post("/api/v1/auth/logout").status_code == 403
    csrf = result.json()["csrf_token"]
    assert client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 204


def test_logged_out_session_cannot_be_replayed(client):
    result = register(client)
    session_token = result.cookies["voot_session"]
    csrf = result.json()["csrf_token"]
    assert client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 204

    client.cookies.set("voot_session", session_token)
    assert client.get("/api/v1/auth/me").status_code == 401


def test_login_rate_limit_returns_retry_after(client):
    register(client)
    for _ in range(10):
        response = client.post(
            "/api/v1/auth/login",
            json={"email": "owner@example.com", "password": "incorrect"},
        )
        assert response.status_code == 401

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@example.com", "password": "incorrect"},
    )
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


def test_bad_credentials_are_rejected(client):
    register(client)
    response = client.post(
        "/api/v1/auth/login", json={"email": "owner@example.com", "password": "wrong"}
    )
    assert response.status_code == 401


def test_duplicate_organization_name_returns_conflict(client):
    register(client, email="first@example.com", organization="Existing Org")
    response = client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": "Existing Org",
            "email": "second@example.com",
            "password": "StrongPassword123!",
            "full_name": "Second Owner",
        },
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "An organization with this name already exists"
