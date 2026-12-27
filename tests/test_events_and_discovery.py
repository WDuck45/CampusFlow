from datetime import timedelta

from app.core.time_utils import utcnow
from tests.conftest import auth_headers, make_event_payload, register_user


def test_event_validation_rules(client, verified_organizer):
    headers = auth_headers(verified_organizer["access_token"])

    # Short description exceeding 200 chars rejected
    too_long = client.post(
        "/api/v1/events",
        headers=headers,
        json=make_event_payload(short_description="x" * 201),
    )
    assert too_long.status_code == 422

    # End time before start time rejected
    start = utcnow() + timedelta(days=3)
    bad_time = client.post(
        "/api/v1/events",
        headers=headers,
        json=make_event_payload(
            event_start_at=start.isoformat(),
            event_end_at=(start - timedelta(hours=1)).isoformat(),
        ),
    )
    assert bad_time.status_code == 422

    # Unsafe javascript: link rejected
    bad_link = client.post(
        "/api/v1/events",
        headers=headers,
        json=make_event_payload(links=[{"label": "Bad", "url": "javascript:alert(1)"}]),
    )
    assert bad_link.status_code == 422

    # publish_now without contact detail rejected
    no_contact = client.post(
        "/api/v1/events",
        headers=headers,
        json=make_event_payload(contact_email=None, contact_phone=None, publish_now=True),
    )
    assert no_contact.status_code == 422


def test_draft_publish_and_ownership_lifecycle(client, verified_organizer, second_organizer):
    org_headers = auth_headers(verified_organizer["access_token"])
    other_headers = auth_headers(second_organizer["access_token"])

    # Create draft without contact details (allowed as draft)
    draft_resp = client.post(
        "/api/v1/events",
        headers=org_headers,
        json=make_event_payload(
            title="Draft Systems Lab",
            long_description=None,
            contact_email=None,
            contact_phone=None,
            publish_now=False,
        ),
    )
    assert draft_resp.status_code == 201, draft_resp.text
    event_id = draft_resp.json()["id"]
    assert draft_resp.json()["status"] == "draft"
    assert draft_resp.json()["long_description"] is None

    # Public cannot view draft
    assert client.get(f"/api/v1/events/{event_id}").status_code == 404
    assert client.get("/api/v1/events").json()["meta"]["total"] == 0

    # Other organizer cannot manage draft
    assert client.post(f"/api/v1/events/{event_id}/publish", headers=other_headers).status_code == 403

    # Cannot publish without contact info
    assert client.post(f"/api/v1/events/{event_id}/publish", headers=org_headers).status_code == 400

    # Add contact info then publish
    patch = client.patch(
        f"/api/v1/events/{event_id}",
        headers=org_headers,
        json={"contact_phone": "+91-9000011111"},
    )
    assert patch.status_code == 200
    pub = client.post(f"/api/v1/events/{event_id}/publish", headers=org_headers)
    assert pub.status_code == 200
    assert pub.json()["status"] == "published"

    # Published event cannot be hard-deleted by organizer
    assert client.delete(f"/api/v1/events/{event_id}", headers=org_headers).status_code == 400


def test_for_you_feed_ranking_by_registrations_and_tabs(client, verified_organizer):
    org_headers = auth_headers(verified_organizer["access_token"])

    ev_ws_low = client.post(
        "/api/v1/events",
        headers=org_headers,
        json=make_event_payload(title="Workshop Low", category_slug="workshop"),
    ).json()
    ev_tech_high = client.post(
        "/api/v1/events",
        headers=org_headers,
        json=make_event_payload(title="Technical Popular", category_slug="technical"),
    ).json()
    ev_other_huge = client.post(
        "/api/v1/events",
        headers=org_headers,
        json=make_event_payload(title="Other Huge", category_slug="others"),
    ).json()

    students = [
        register_user(client, email=f"s{i}@vitstudent.ac.in", full_name=f"Student {i}")
        for i in range(4)
    ]

    # ev_tech_high gets 2 registrations, ev_ws_low gets 1, ev_other_huge gets 3
    for s in students[:2]:
        assert client.post(
            f"/api/v1/events/{ev_tech_high['id']}/register",
            headers=auth_headers(s["access_token"]),
        ).status_code == 201
    assert client.post(
        f"/api/v1/events/{ev_ws_low['id']}/register",
        headers=auth_headers(students[0]["access_token"]),
    ).status_code == 201
    for s in students[:3]:
        assert client.post(
            f"/api/v1/events/{ev_other_huge['id']}/register",
            headers=auth_headers(s["access_token"]),
        ).status_code == 201

    # Harshil picks workshop + technical interests at signup
    harshil = register_user(
        client,
        email="harshil@vitstudent.ac.in",
        full_name="Harshil",
        interest_categories=["workshop", "technical"],
    )
    h_headers = auth_headers(harshil["access_token"])

    for_you = client.get("/api/v1/events/for-you", headers=h_headers)
    assert for_you.status_code == 200
    items = for_you.json()["items"]
    assert [e["title"] for e in items] == ["Technical Popular", "Workshop Low"]
    assert items[0]["registration_count"] == 2
    assert items[0]["event_time_display"]
    assert "IST" in items[0]["event_time_display"]

    # Tabs work cleanly
    other_tab = client.get("/api/v1/events?category=others", headers=h_headers).json()
    assert [e["title"] for e in other_tab["items"]] == ["Other Huge"]

    # Bookmark / save flow is idempotent
    assert client.post(f"/api/v1/events/{ev_ws_low['id']}/save", headers=h_headers).status_code == 200
    assert client.post(f"/api/v1/events/{ev_ws_low['id']}/save", headers=h_headers).status_code == 200
    saved = client.get("/api/v1/users/me/saved-events", headers=h_headers).json()
    assert len(saved) == 1
    assert saved[0]["id"] == ev_ws_low["id"]
    assert saved[0]["is_saved"] is True

    # Unsave removes it
    assert client.delete(f"/api/v1/events/{ev_ws_low['id']}/save", headers=h_headers).status_code == 200
    assert client.get("/api/v1/users/me/saved-events", headers=h_headers).json() == []

    # Updating interests changes For You feed
    client.put(
        "/api/v1/users/me/interests",
        headers=h_headers,
        json={"interest_categories": ["others"]},
    )
    updated_feed = client.get("/api/v1/events/for-you", headers=h_headers).json()
    assert [e["title"] for e in updated_feed["items"]] == ["Other Huge"]
