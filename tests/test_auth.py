from conftest import register


def test_register_login_and_logout_are_cookie_protected(client):
    result = register(client)
    assert result.json()["user"]["role"] == "ADMIN"
    assert result.cookies.get("voot_session")
    assert client.get("/api/v1/auth/me").status_code == 200
    assert client.post("/api/v1/auth/logout").status_code == 403
    csrf = result.json()["csrf_token"]
    assert client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 204


def test_bad_credentials_are_rejected(client):
    register(client)
    response = client.post(
        "/api/v1/auth/login", json={"email": "owner@example.com", "password": "wrong"}
    )
    assert response.status_code == 401
