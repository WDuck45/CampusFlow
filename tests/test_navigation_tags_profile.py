from datetime import timedelta

from app.core.time_utils import utcnow
from tests.conftest import auth_headers, make_event_payload, register_user


def test_navigation_main_tabs_and_five_subtabs(client, verified_organizer):
    # Public navigation locks Publish and Profile until authenticated
    anon_nav = client.get("/api/v1/navigation").json()
    assert [t["name"] for t in anon_nav["main_tabs"]] == ["Events", "Publish", "Profile"]
    assert anon_nav["main_tabs"][0]["enabled"] is True
    assert anon_nav["main_tabs"][1]["enabled"] is False
    assert anon_nav["main_tabs"][2]["enabled"] is False

    sub_names = [s["name"] for s in anon_nav["event_sub_tabs"]]
    assert sub_names == ["For You", "Workshop", "Hackathon", "Technical", "Finance", "Others"]
    assert len(anon_nav["predefined_tags"]) > 0

    # Student unlocks Events and Profile, but Publish stays locked until organizer verification
    student = register_user(client, email="nav.student2026@vitstudent.ac.in")
    st_nav = client.get(
        "/api/v1/navigation", headers=auth_headers(student["access_token"])
    ).json()
    assert st_nav["main_tabs"][0]["enabled"] is True
    assert st_nav["main_tabs"][1]["enabled"] is False
    assert st_nav["main_tabs"][2]["enabled"] is True

    # Verified organizer unlocks all 3 main tabs
    org_nav = client.get(
        "/api/v1/navigation", headers=auth_headers(verified_organizer["access_token"])
    ).json()
    assert all(t["enabled"] for t in org_nav["main_tabs"])


def test_predefined_tags_validation_and_search(client, verified_organizer):
    headers = auth_headers(verified_organizer["access_token"])

    # Invalid custom tag rejected
    bad = client.post(
        "/api/v1/events",
        headers=headers,
        json=make_event_payload(tags=["random-unlisted-tag"]),
    )
    assert bad.status_code == 422

    # Tag catalog endpoint supports filtering by sub-tab
    finance_tags = client.get("/api/v1/tags?category=finance").json()
    assert any(t["slug"] == "fintech" for t in finance_tags)

    # Create events across Finance and Hackathon using predefined tags
    client.post(
        "/api/v1/events",
        headers=headers,
        json=make_event_payload(
            title="Campus Quant Night",
            category_slug="finance",
            tags=["fintech", "quant"],
        ),
    )
    client.post(
        "/api/v1/events",
        headers=headers,
        json=make_event_payload(
            title="Python Bootcamp",
            category_slug="workshop",
            tags=["python", "beginners"],
        ),
    )

    # Filter by ?tag=
    by_tag = client.get("/api/v1/events?tag=quant").json()
    assert [e["title"] for e in by_tag["items"]] == ["Campus Quant Night"]

    # Free-text keyword search matches tags too
    by_q = client.get("/api/v1/events?q=fintech").json()
    assert [e["title"] for e in by_q["items"]] == ["Campus Quant Night"]


def test_event_detail_window_payload_and_profile_tab(client, verified_organizer):
    org_headers = auth_headers(verified_organizer["access_token"])

    # Register WITHOUT full_name to test automatic extraction from email
    reg_resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": "harshil.patel2026@vitstudent.ac.in",
            "password": "StrongPassword1!",
            "branch": "CSE",
            "year_of_study": 1,
            "interest_categories": ["workshop", "finance"],
        },
    )
    assert reg_resp.status_code == 201, reg_resp.text
    harshil = reg_resp.json()
    assert harshil["user"]["full_name"] == "Harshil Patel"
    assert harshil["user"]["extracted_name_from_email"] == "Harshil Patel"
    assert harshil["user"]["branch"] == "CSE"
    assert harshil["user"]["year_of_study"] == 1
    h_headers = auth_headers(harshil["access_token"])

    # Create upcoming event with full details (big window modal payload)
    ev = client.post(
        "/api/v1/events",
        headers=org_headers,
        json=make_event_payload(
            title="Deep Dive Python",
            category_slug="workshop",
            long_description="Full agenda, prerequisites, setup guide, and Q&A.",
            tags=["python", "beginners"],
        ),
    ).json()
    reg = client.post(f"/api/v1/events/{ev['id']}/register", headers=h_headers).json()

    detail = client.get(f"/api/v1/events/{ev['id']}", headers=h_headers).json()
    assert detail["long_description"] == "Full agenda, prerequisites, setup guide, and Q&A."
    assert detail["my_ticket_code"] == reg["ticket_code"]
    assert detail["can_register"] is False
    assert detail["can_manage"] is False
    assert [t["slug"] for t in detail["tag_options"]] == ["python", "beginners"]

    # Create a past completed event that Harshil participated in
    past_start = utcnow() - timedelta(days=5)
    past_ev = client.post(
        "/api/v1/events",
        headers=org_headers,
        json=make_event_payload(
            title="Past Orientation Lab",
            category_slug="others",
            event_start_at=past_start.isoformat(),
            event_end_at=(past_start + timedelta(hours=2)).isoformat(),
            tags=["orientation"],
            publish_now=True,
        ),
    ).json()
    # Mark event completed; insert registration directly via organizer/DB test fixture?
    # Simpler: create an upcoming event, register, check in, then mark completed!
    soon_ev = client.post(
        "/api/v1/events",
        headers=org_headers,
        json=make_event_payload(
            title="Completed Git Bootcamp",
            category_slug="workshop",
            tags=["git", "beginners"],
            publish_now=True,
        ),
    ).json()
    soon_reg = client.post(f"/api/v1/events/{soon_ev['id']}/register", headers=h_headers).json()
    assert (
        client.post(
            f"/api/v1/events/{soon_ev['id']}/registrations/{soon_reg['id']}/check-in",
            headers=org_headers,
        ).status_code
        == 200
    )
    assert client.post(f"/api/v1/events/{soon_ev['id']}/complete", headers=org_headers).status_code == 200
    assert past_ev["status"] == "published"

    # Profile tab bundles all 6 required fields + updates
    profile = client.get("/api/v1/profile", headers=h_headers).json()
    assert profile["name"] == "Harshil Patel"
    assert profile["email"] == "harshil.patel2026@vitstudent.ac.in"
    assert profile["branch"] == "CSE"
    assert profile["year_of_study"] == 1
    assert {i["slug"] for i in profile["interests"]} == {"workshop", "finance"}
    assert profile["past_events_count"] == 1
    assert profile["attended_events_count"] == 1
    assert profile["past_events"][0]["title"] == "Completed Git Bootcamp"
    assert profile["past_events"][0]["attended"] is True
    assert profile["upcoming_registrations_count"] == 1

    # Update profile branch, year_of_study, and interests
    updated = client.patch(
        "/api/v1/profile",
        headers=h_headers,
        json={"branch": "CSE (AI & ML)", "year_of_study": 2, "interest_categories": ["hackathon"]},
    ).json()
    assert updated["branch"] == "CSE (AI & ML)"
    assert updated["year_of_study"] == 2
    assert [i["slug"] for i in updated["interests"]] == ["hackathon"]
    # Invalid year rejected
    assert client.patch("/api/v1/profile", headers=h_headers, json={"year_of_study": 6}).status_code == 422
