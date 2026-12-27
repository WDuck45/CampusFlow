from tests.conftest import auth_headers, make_event_payload, register_user


def test_health_endpoint(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "database": "connected"}


def test_register_rejects_non_vit_email_domains(client):
    for bad_email in [
        "student@gmail.com",
        "fake@vitstudent.ac.in.evil.com",
        "@vitstudent.ac.in",
        "not-an-email",
    ]:
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "email": bad_email,
                "password": "StrongPassword1!",
                "full_name": "Bad Domain",
            },
        )
        assert resp.status_code == 422, f"Expected 422 for {bad_email}, got {resp.status_code}"


def test_register_normalizes_email_and_stores_interests(client):
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": "  Harshil.Patel2026@VITSTUDENT.AC.IN ",
            "password": "StrongPassword1!",
            "full_name": "Harshil Patel",
            "reg_number": "26bce0119",
            "interest_categories": ["Workshop", "technical", "workshop"],
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["user"]["email"] == "harshil.patel2026@vitstudent.ac.in"
    assert data["user"]["reg_number"] == "26BCE0119"
    assert data["user"]["role"] == "student"
    assert data["user"]["is_verified_organizer"] is False
    slugs = {item["slug"] for item in data["user"]["interests"]}
    assert slugs == {"workshop", "technical"}


def test_duplicate_registration_and_login_flow(client):
    register_user(client, email="dup@vitstudent.ac.in", password="Password123!")
    dup = client.post(
        "/api/v1/auth/register",
        json={
            "email": "dup@vitstudent.ac.in",
            "password": "Password123!",
            "full_name": "Duplicate User",
        },
    )
    assert dup.status_code == 409

    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "dup@vitstudent.ac.in", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    good_login = client.post(
        "/api/v1/auth/login",
        json={"email": "dup@vitstudent.ac.in", "password": "Password123!"},
    )
    assert good_login.status_code == 200
    assert "access_token" in good_login.json()


def test_unverified_organizer_blocked_until_externally_approved(client, admin_headers):
    org_data = register_user(
        client,
        email="pending.org@vitstudent.ac.in",
        full_name="Pending Lead",
        role="organizer",
        organization_name="Robotics Club",
    )
    assert org_data["user"]["organizer_verification_status"] == "pending"
    assert org_data["user"]["is_verified_organizer"] is False
    headers = auth_headers(org_data["access_token"])

    # Cannot host before external approval
    blocked = client.post("/api/v1/events", headers=headers, json=make_event_payload())
    assert blocked.status_code == 403

    # Bad admin key rejected
    bad_key = client.get(
        "/api/v1/admin/organizers/pending", headers={"X-Admin-API-Key": "wrong"}
    )
    assert bad_key.status_code == 403

    # Pending list includes organizer
    pending_resp = client.get("/api/v1/admin/organizers/pending", headers=admin_headers)
    assert pending_resp.status_code == 200
    assert any(u["email"] == "pending.org@vitstudent.ac.in" for u in pending_resp.json())

    # Admin approves organizer
    approve = client.post(
        f"/api/v1/admin/organizers/{org_data['user']['id']}/verify",
        headers=admin_headers,
        json={"decision": "approved"},
    )
    assert approve.status_code == 200
    assert approve.json()["is_verified_organizer"] is True

    # Now organizer can create event
    created = client.post("/api/v1/events", headers=headers, json=make_event_payload())
    assert created.status_code == 201


def test_env_allowlist_and_db_allowlist_auto_verify_organizer(client, admin_headers):
    # Pre-configured via ORGANIZER_ALLOWLIST_EMAILS env var
    env_org = register_user(
        client,
        email="allowlisted.lead2023@vitstudent.ac.in",
        full_name="Env Lead",
        role="organizer",
        organization_name="GDG VIT",
    )
    assert env_org["user"]["is_verified_organizer"] is True
    assert env_org["user"]["organizer_verified_by"] == "external_allowlist"

    # Student requests organizer status; adding to allowlist auto-approves pending request
    student = register_user(client, email="rising.lead2024@vitstudent.ac.in", role="student")
    req = client.post(
        "/api/v1/users/me/request-organizer",
        headers=auth_headers(student["access_token"]),
        json={"organization_name": "AI Club VIT", "proof_note": "Elected secretary"},
    )
    assert req.status_code == 200
    assert req.json()["organizer_verification_status"] == "pending"

    add_allow = client.post(
        "/api/v1/admin/allowlist",
        headers=admin_headers,
        json={"email": "rising.lead2024@vitstudent.ac.in", "organization_name": "AI Club VIT"},
    )
    assert add_allow.status_code == 201

    me = client.get("/api/v1/users/me", headers=auth_headers(student["access_token"]))
    assert me.status_code == 200
    assert me.json()["is_verified_organizer"] is True
