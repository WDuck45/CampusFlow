from urllib.parse import parse_qs, urlparse

from google.oauth2 import id_token as google_id_token

from app.core.config import get_settings
from tests.conftest import auth_headers, make_event_payload, register_user

TEST_GOOGLE_CLIENT_ID = "123456789-test.apps.googleusercontent.com"
TEST_GOOGLE_CLIENT_SECRET = "test-google-secret"


def _enable_google(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", TEST_GOOGLE_CLIENT_ID)
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", TEST_GOOGLE_CLIENT_SECRET)
    monkeypatch.setenv("GOOGLE_REDIRECT_URI", "http://127.0.0.1:8000/api/v1/auth/google/callback")
    get_settings.cache_clear()


def _mock_google_claims(monkeypatch, claims: dict):
    def _fake_verify(_token, _request, audience=None):
        assert audience == TEST_GOOGLE_CLIENT_ID
        return claims

    monkeypatch.setattr(google_id_token, "verify_oauth2_token", _fake_verify)


def test_google_config_and_unconfigured_fails_closed(client, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "")
    get_settings.cache_clear()

    cfg = client.get("/api/v1/auth/google/config").json()
    assert cfg["enabled"] is False
    assert cfg["allowed_domain"] == "vitstudent.ac.in"
    assert cfg["hosted_domain_param"] == "vitstudent.ac.in"

    resp = client.post("/api/v1/auth/google", json={"id_token": "dummy-google-token-value"})
    assert resp.status_code == 503


def test_google_rejects_invalid_token_non_vit_domain_and_missing_hd(client, monkeypatch):
    _enable_google(monkeypatch)

    def _raise_invalid(_token, _request, audience=None):
        raise ValueError("Token expired")

    monkeypatch.setattr(google_id_token, "verify_oauth2_token", _raise_invalid)
    assert (
        client.post("/api/v1/auth/google", json={"id_token": "expired-token-value"}).status_code
        == 401
    )

    # Personal Gmail rejected
    _mock_google_claims(
        monkeypatch,
        {
            "iss": "https://accounts.google.com",
            "sub": "google-sub-gmail",
            "email": "someone@gmail.com",
            "email_verified": True,
            "name": "Gmail User",
        },
    )
    assert (
        client.post("/api/v1/auth/google", json={"id_token": "gmail-token-value"}).status_code == 403
    )

    # @vitstudent.ac.in email WITHOUT matching Google Workspace 'hd' claim rejected
    _mock_google_claims(
        monkeypatch,
        {
            "iss": "https://accounts.google.com",
            "sub": "google-sub-no-hd",
            "email": "spoof2026@vitstudent.ac.in",
            "email_verified": True,
            "hd": "other.edu",
        },
    )
    assert (
        client.post("/api/v1/auth/google", json={"id_token": "spoof-hd-token-value"}).status_code
        == 403
    )

    # Unverified Google email rejected
    _mock_google_claims(
        monkeypatch,
        {
            "iss": "https://accounts.google.com",
            "sub": "google-sub-unverified",
            "email": "unverified2026@vitstudent.ac.in",
            "email_verified": False,
            "hd": "vitstudent.ac.in",
        },
    )
    assert (
        client.post("/api/v1/auth/google", json={"id_token": "unverified-token-val"}).status_code
        == 403
    )


def test_google_signup_login_account_linking_and_organizer_gate(client, monkeypatch):
    _enable_google(monkeypatch)
    _mock_google_claims(
        monkeypatch,
        {
            "iss": "https://accounts.google.com",
            "sub": "google-sub-harshil",
            "email": "harshil.patel2026@vitstudent.ac.in",
            "email_verified": True,
            "hd": "vitstudent.ac.in",
            "picture": "https://lh3.googleusercontent.com/avatar.png",
        },
    )

    # First sign-in creates account, extracts name from email, stores onboarding fields
    first = client.post(
        "/api/v1/auth/google",
        json={
            "id_token": "valid-google-token-1",
            "branch": "CSE",
            "year_of_study": 1,
            "interest_categories": ["workshop", "finance"],
        },
    )
    assert first.status_code == 200, first.text
    data1 = first.json()
    assert data1["is_new_user"] is True
    assert data1["user"]["full_name"] == "Harshil Patel"
    assert data1["user"]["auth_provider"] == "google"
    assert data1["user"]["avatar_url"] == "https://lh3.googleusercontent.com/avatar.png"
    assert data1["user"]["branch"] == "CSE"
    assert data1["user"]["year_of_study"] == 1
    assert {i["slug"] for i in data1["user"]["interests"]} == {"workshop", "finance"}

    # Password login on Google-only account fails gracefully with helpful message
    pw_attempt = client.post(
        "/api/v1/auth/login",
        json={"email": "harshil.patel2026@vitstudent.ac.in", "password": "SomePassword1!"},
    )
    assert pw_attempt.status_code == 401
    assert "Google Sign-In" in pw_attempt.json()["detail"]

    # Second Google sign-in returns same user with is_new_user=False
    second = client.post("/api/v1/auth/google", json={"id_token": "valid-google-token-2"})
    assert second.status_code == 200
    assert second.json()["is_new_user"] is False
    assert second.json()["user"]["id"] == data1["user"]["id"]

    # Link Google to an existing local password account -> auth_provider='both'
    local = register_user(client, email="existing.local2025@vitstudent.ac.in", password="Password123!")
    _mock_google_claims(
        monkeypatch,
        {
            "iss": "https://accounts.google.com",
            "sub": "google-sub-linked",
            "email": "existing.local2025@vitstudent.ac.in",
            "email_verified": True,
            "hd": "vitstudent.ac.in",
            "name": "Existing Local",
        },
    )
    linked = client.post("/api/v1/auth/google", json={"id_token": "valid-link-token-1"})
    assert linked.status_code == 200
    assert linked.json()["is_new_user"] is False
    assert linked.json()["user"]["id"] == local["user"]["id"]
    assert linked.json()["user"]["auth_provider"] == "both"

    # Mismatched google_sub for already-linked email rejected with 409
    _mock_google_claims(
        monkeypatch,
        {
            "iss": "https://accounts.google.com",
            "sub": "different-google-sub",
            "email": "existing.local2025@vitstudent.ac.in",
            "email_verified": True,
            "hd": "vitstudent.ac.in",
        },
    )
    conflict = client.post("/api/v1/auth/google", json={"id_token": "conflict-token-val"})
    assert conflict.status_code == 409

    # Organizer role via Google still requires external verification!
    _mock_google_claims(
        monkeypatch,
        {
            "iss": "https://accounts.google.com",
            "sub": "google-sub-org",
            "email": "unverified.org2024@vitstudent.ac.in",
            "email_verified": True,
            "hd": "vitstudent.ac.in",
            "name": "Club Lead",
        },
    )
    org_resp = client.post(
        "/api/v1/auth/google",
        json={
            "id_token": "valid-org-token-1",
            "role": "organizer",
            "organization_name": "Finance Club VIT",
        },
    )
    assert org_resp.status_code == 200
    assert org_resp.json()["user"]["organizer_verification_status"] == "pending"
    assert (
        client.post(
            "/api/v1/events",
            headers=auth_headers(org_resp.json()["access_token"]),
            json=make_event_payload(),
        ).status_code
        == 403
    )


def test_google_oauth_url_and_callback_flow(client, monkeypatch):
    _enable_google(monkeypatch)
    start = client.get("/api/v1/auth/google/login")
    assert start.status_code == 200
    payload = start.json()
    parsed = urlparse(payload["authorization_url"])
    qs = parse_qs(parsed.query)
    assert qs["hd"] == ["vitstudent.ac.in"]
    assert qs["client_id"] == [TEST_GOOGLE_CLIENT_ID]
    assert qs["state"] == [payload["state"]]

    # Invalid state rejected
    bad_state = client.get("/api/v1/auth/google/callback?code=abc&state=tampered")
    assert bad_state.status_code == 400

    # Mock token exchange + ID token verification
    import app.api.v1.auth as auth_router

    monkeypatch.setattr(auth_router, "exchange_google_auth_code", lambda _code: "exchanged-id-token")
    _mock_google_claims(
        monkeypatch,
        {
            "iss": "https://accounts.google.com",
            "sub": "google-sub-oauth-cb",
            "email": "callback.student2026@vitstudent.ac.in",
            "email_verified": True,
            "hd": "vitstudent.ac.in",
            "name": "Callback Student",
        },
    )
    cb = client.get(f"/api/v1/auth/google/callback?code=goodcode&state={payload['state']}")
    assert cb.status_code == 200
    assert cb.json()["is_new_user"] is True
    assert cb.json()["user"]["email"] == "callback.student2026@vitstudent.ac.in"
    assert cb.json()["user"]["auth_provider"] == "google"
