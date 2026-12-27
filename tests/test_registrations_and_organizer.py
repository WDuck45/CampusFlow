import csv
import io
from datetime import timedelta

from app.core.time_utils import utcnow
from tests.conftest import auth_headers, make_event_payload, register_user


def test_capacity_waitlist_promotion_and_duplicate_guard(client, verified_organizer):
    org_headers = auth_headers(verified_organizer["access_token"])
    event = client.post(
        "/api/v1/events",
        headers=org_headers,
        json=make_event_payload(capacity=2, waitlist_enabled=True),
    ).json()
    event_id = event["id"]

    users = [
        register_user(client, email=f"p{i}@vitstudent.ac.in", full_name=f"Participant {i}")
        for i in range(1, 5)
    ]

    r1 = client.post(f"/api/v1/events/{event_id}/register", headers=auth_headers(users[0]["access_token"]))
    r2 = client.post(f"/api/v1/events/{event_id}/register", headers=auth_headers(users[1]["access_token"]))
    r3 = client.post(f"/api/v1/events/{event_id}/register", headers=auth_headers(users[2]["access_token"]))
    r4 = client.post(f"/api/v1/events/{event_id}/register", headers=auth_headers(users[3]["access_token"]))

    assert r1.status_code == 201 and r1.json()["status"] == "registered"
    assert r2.status_code == 201 and r2.json()["status"] == "registered"
    assert r3.status_code == 201 and r3.json()["status"] == "waitlisted"
    assert r3.json()["waitlist_position"] == 1
    assert r4.status_code == 201 and r4.json()["status"] == "waitlisted"
    assert r4.json()["waitlist_position"] == 2

    # Duplicate active registration blocked
    dup = client.post(f"/api/v1/events/{event_id}/register", headers=auth_headers(users[0]["access_token"]))
    assert dup.status_code == 409

    # User 1 cancels -> User 3 promoted automatically!
    cancel = client.delete(
        f"/api/v1/events/{event_id}/register",
        headers=auth_headers(users[0]["access_token"]),
    )
    assert cancel.status_code == 200
    assert cancel.json()["promoted_user_email"] == users[2]["user"]["email"]

    # User 3 now holds confirmed seat; User 4 moved to waitlist position 1
    u3_regs = client.get("/api/v1/users/me/registrations", headers=auth_headers(users[2]["access_token"])).json()
    assert u3_regs[0]["status"] == "registered"
    assert u3_regs[0]["promoted_from_waitlist_at"] is not None

    u4_regs = client.get("/api/v1/users/me/registrations", headers=auth_headers(users[3]["access_token"])).json()
    assert u4_regs[0]["status"] == "waitlisted"
    assert u4_regs[0]["waitlist_position"] == 1

    # Re-registering after cancelling works cleanly (re-enters waitlist)
    r1_again = client.post(
        f"/api/v1/events/{event_id}/register",
        headers=auth_headers(users[0]["access_token"]),
    )
    assert r1_again.status_code == 201
    assert r1_again.json()["status"] == "waitlisted"
    assert r1_again.json()["waitlist_position"] == 2


def test_deadline_enforcement_check_in_csv_export_and_summary(client, verified_organizer):
    org_headers = auth_headers(verified_organizer["access_token"])

    # Past deadline event blocks registration
    closed_event = client.post(
        "/api/v1/events",
        headers=org_headers,
        json=make_event_payload(
            title="Closed Deadline Event",
            registration_deadline=(utcnow() - timedelta(minutes=10)).isoformat(),
        ),
    ).json()
    late_student = register_user(client, email="late@vitstudent.ac.in", full_name="Late Student")
    assert (
        client.post(
            f"/api/v1/events/{closed_event['id']}/register",
            headers=auth_headers(late_student["access_token"]),
        ).status_code
        == 400
    )

    # Open event with formula-like note to verify CSV neutralization
    open_event = client.post(
        "/api/v1/events",
        headers=org_headers,
        json=make_event_payload(title="Check-in Workshop", capacity=10),
    ).json()
    s1 = register_user(client, email="alice@vitstudent.ac.in", full_name="Alice Rao", reg_number="25BCE0111")
    s2 = register_user(client, email="bob@vitstudent.ac.in", full_name="Bob Das", reg_number="25BCE0222")

    reg1 = client.post(
        f"/api/v1/events/{open_event['id']}/register",
        headers=auth_headers(s1["access_token"]),
        json={"note": "=SUM(1,2)"},
    ).json()
    client.post(
        f"/api/v1/events/{open_event['id']}/register",
        headers=auth_headers(s2["access_token"]),
    )

    # Check in Alice by ticket code
    checkin = client.post(
        f"/api/v1/events/{open_event['id']}/check-in-by-code",
        headers=org_headers,
        json={"ticket_code": reg1["ticket_code"].lower()},
    )
    assert checkin.status_code == 200
    assert checkin.json()["status"] == "checked_in"

    # Double check-in rejected
    assert (
        client.post(
            f"/api/v1/events/{open_event['id']}/registrations/{reg1['id']}/check-in",
            headers=org_headers,
        ).status_code
        == 409
    )

    # Participant list filtering & search
    participants = client.get(
        f"/api/v1/events/{open_event['id']}/registrations?status=checked_in&q=Alice",
        headers=org_headers,
    ).json()
    assert participants["counts"]["active_total"] == 2
    assert participants["counts"]["checked_in"] == 1
    assert len(participants["items"]) == 1
    assert participants["items"][0]["user"]["email"] == "alice@vitstudent.ac.in"

    # CSV export neutralizes formula injection
    csv_resp = client.get(
        f"/api/v1/events/{open_event['id']}/registrations/export",
        headers=org_headers,
    )
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    rows = list(csv.DictReader(io.StringIO(csv_resp.text)))
    assert len(rows) == 2
    alice_row = next(r for r in rows if r["email"] == "alice@vitstudent.ac.in")
    assert alice_row["note"] == "'=SUM(1,2)"

    # Organizer summary
    summary = client.get("/api/v1/organizer/summary", headers=org_headers).json()
    assert summary["total_events"] == 2
    assert summary["published_events"] == 2
    assert summary["total_active_registrations"] == 2
    assert summary["total_checked_in"] == 1
    assert summary["check_in_rate_percent"] == 50.0
