from tests.conftest import auth_headers, make_event_payload, register_user


def test_unauthenticated_and_student_authorization_guards(client, verified_organizer):
    org_headers = auth_headers(verified_organizer["access_token"])
    ev = client.post("/api/v1/events", headers=org_headers, json=make_event_payload()).json()

    # Unauthenticated calls rejected with 401
    for method, path in [
        ("GET", "/api/v1/profile"),
        ("GET", "/api/v1/users/me"),
        ("GET", "/api/v1/events/for-you"),
        ("POST", f"/api/v1/events/{ev['id']}/save"),
        ("POST", f"/api/v1/events/{ev['id']}/register"),
        ("GET", "/api/v1/organizer/summary"),
    ]:
        resp = client.request(method, path)
        assert resp.status_code == 401, f"Expected 401 for {method} {path}, got {resp.status_code}"

    # Regular student cannot access organizer endpoints (403)
    student = register_user(client, email="guard.student2026@vitstudent.ac.in")
    st_headers = auth_headers(student["access_token"])
    assert client.post("/api/v1/events", headers=st_headers, json=make_event_payload()).status_code == 403
    assert client.get("/api/v1/organizer/events", headers=st_headers).status_code == 403
    assert client.get(f"/api/v1/events/{ev['id']}/registrations", headers=st_headers).status_code == 403


def test_capacity_full_without_waitlist_and_draft_cancelled_guards(client, verified_organizer):
    org_headers = auth_headers(verified_organizer["access_token"])

    # Draft blocks registration and bookmarking
    draft = client.post(
        "/api/v1/events",
        headers=org_headers,
        json=make_event_payload(title="Unpublished Draft", publish_now=False),
    ).json()
    s1 = register_user(client, email="edge1@vitstudent.ac.in")
    s2 = register_user(client, email="edge2@vitstudent.ac.in")
    assert client.post(f"/api/v1/events/{draft['id']}/register", headers=auth_headers(s1["access_token"])).status_code == 400
    assert client.post(f"/api/v1/events/{draft['id']}/save", headers=auth_headers(s1["access_token"])).status_code == 400

    # Draft can be deleted cleanly by owner
    assert client.delete(f"/api/v1/events/{draft['id']}", headers=org_headers).status_code == 204
    assert client.get(f"/api/v1/events/{draft['id']}", headers=org_headers).status_code == 404

    # Capacity=1 with waitlist_enabled=False blocks second student (409)
    no_wait = client.post(
        "/api/v1/events",
        headers=org_headers,
        json=make_event_payload(title="Strict Cap Event", capacity=1, waitlist_enabled=False),
    ).json()
    assert client.post(f"/api/v1/events/{no_wait['id']}/register", headers=auth_headers(s1["access_token"])).status_code == 201
    assert client.post(f"/api/v1/events/{no_wait['id']}/register", headers=auth_headers(s2["access_token"])).status_code == 409

    # Cancelling event blocks new registrations & republishing
    assert client.post(
        f"/api/v1/events/{no_wait['id']}/cancel",
        headers=org_headers,
        json={"reason": "Venue unavailable"},
    ).status_code == 200
    assert client.post(f"/api/v1/events/{no_wait['id']}/publish", headers=org_headers).status_code == 400
    s3 = register_user(client, email="edge3@vitstudent.ac.in")
    assert client.post(f"/api/v1/events/{no_wait['id']}/register", headers=auth_headers(s3["access_token"])).status_code == 400


def test_checked_in_cancel_rules_and_contact_removal_guard(client, verified_organizer):
    org_headers = auth_headers(verified_organizer["access_token"])
    ev = client.post("/api/v1/events", headers=org_headers, json=make_event_payload()).json()

    # Cannot strip both contact fields from a published event
    assert (
        client.patch(
            f"/api/v1/events/{ev['id']}",
            headers=org_headers,
            json={"contact_email": None, "contact_phone": None},
        ).status_code
        == 400
    )

    student = register_user(client, email="attendee@vitstudent.ac.in")
    st_headers = auth_headers(student["access_token"])
    reg = client.post(f"/api/v1/events/{ev['id']}/register", headers=st_headers).json()
    assert (
        client.post(
            f"/api/v1/events/{ev['id']}/registrations/{reg['id']}/check-in",
            headers=org_headers,
        ).status_code
        == 200
    )

    # Attendee cannot self-cancel after check-in; organizer can remove
    assert client.delete(f"/api/v1/events/{ev['id']}/register", headers=st_headers).status_code == 400
    assert (
        client.delete(
            f"/api/v1/events/{ev['id']}/registrations/{reg['id']}",
            headers=org_headers,
        ).status_code
        == 200
    )


def test_for_you_fallback_and_openapi_schema(client, verified_organizer):
    org_headers = auth_headers(verified_organizer["access_token"])
    client.post(
        "/api/v1/events",
        headers=org_headers,
        json=make_event_payload(title="Campus Tech Event", category_slug="technical"),
    )

    # Student with no interests gets fallback popular events cleanly
    no_int = register_user(client, email="noint@vitstudent.ac.in", interest_categories=[])
    fy_empty = client.get("/api/v1/events/for-you", headers=auth_headers(no_int["access_token"])).json()
    assert fy_empty["fallback_used"] is True
    assert len(fy_empty["items"]) == 1

    # Student with interest in empty category also falls back cleanly
    finance_only = register_user(client, email="fin@vitstudent.ac.in", interest_categories=["finance"])
    fy_fin = client.get("/api/v1/events/for-you", headers=auth_headers(finance_only["access_token"])).json()
    assert fy_fin["fallback_used"] is True
    assert fy_fin["items"][0]["title"] == "Campus Tech Event"

    # OpenAPI schema contains core routes
    spec = client.get("/openapi.json").json()
    assert spec["openapi"].startswith("3.")
    for path in [
        "/api/v1/navigation",
        "/api/v1/auth/google",
        "/api/v1/profile",
        "/api/v1/events/for-you",
        "/api/v1/tags",
        "/api/v1/events/{event_id}/registrations/export",
    ]:
        assert path in spec["paths"], f"Missing OpenAPI path: {path}"
