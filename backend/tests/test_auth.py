from fastapi.testclient import TestClient

from app import auth
from app.main import app


def test_account_session_and_reset(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "auth.sqlite3")
    monkeypatch.setattr(auth, "APP_ORIGIN", "https://testserver")
    monkeypatch.setattr(auth, "COOKIE_SECURE", True)
    auth.attempts.clear()
    links = []
    monkeypatch.setattr(auth, "send_link", lambda email, purpose, token: links.append((purpose, token)))

    with TestClient(app, base_url="https://testserver") as client:
        headers = {"Origin": "https://testserver"}
        credentials = {"email": "person@example.com", "password": "a-long-test-password"}
        assert client.get("/auth/check").status_code == 401
        assert client.post("/auth/register", json=credentials, headers=headers).status_code == 202
        assert client.post("/auth/login", json=credentials, headers=headers).status_code == 401
        old_token = links.pop()[1]
        assert client.post("/auth/register", json=credentials, headers=headers).status_code == 202
        assert client.get("/auth/verify", params={"token": old_token}).status_code == 400
        assert client.get("/auth/verify", params={"token": links.pop()[1]}, follow_redirects=False).status_code == 303
        assert client.post("/auth/login", json=credentials, headers=headers).status_code == 200
        assert client.get("/auth/check").status_code == 204
        assert client.post("/auth/forgot", json={"email": credentials["email"]}, headers=headers).status_code == 202
        token = links.pop()[1]
        assert client.post("/auth/reset", json={"token": token, "password": "a-new-test-password"}, headers=headers).status_code == 200
        assert client.get("/auth/check").status_code == 401
        assert client.post("/auth/reset", json={"token": token, "password": "another-password"}, headers=headers).status_code == 400
        assert client.post("/auth/login", json={**credentials, "password": "a-new-test-password"}, headers=headers).status_code == 200
        assert client.post("/auth/logout", headers=headers).status_code == 200
        assert client.get("/auth/check").status_code == 401
        assert client.post("/auth/login", json=credentials).status_code == 403


def test_doctor_registration_requires_single_use_invitation(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "DB_PATH", tmp_path / "auth.sqlite3")
    monkeypatch.setattr(auth, "APP_ORIGIN", "https://testserver")
    monkeypatch.setenv("CONSULTATION_DOCTOR_NAME", "Test clinician")
    code = "a-test-invitation-123456789"
    monkeypatch.setenv("DOCTOR_SIGNUP_INVITES", '{"clinic":"' + code + '"}')
    auth.attempts.clear()
    headers = {"Origin": "https://testserver"}
    credentials = {"email": "doctor@example.org", "password": "long-test-password"}
    with TestClient(app, base_url="https://testserver") as client:
        assert client.post("/auth/register-doctor", headers=headers, json={
            **credentials, "invitation": "incorrect-invitation-123456",
        }).status_code == 403
        assert client.post("/auth/register-doctor", headers=headers, json={
            **credentials, "invitation": code,
        }).status_code == 201
        assert client.post("/auth/register-doctor", headers=headers, json={
            **credentials, "email": "another@example.org", "invitation": code,
        }).status_code == 409
        assert client.post("/auth/login", headers=headers, json=credentials).json()["role"] == "doctor"
