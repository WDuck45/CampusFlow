from tests.conftest import auth_headers, make_event_payload

# Minimal valid 1x1 PNG bytes
VALID_PNG = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4\x89"
    b"\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


def test_cover_upload_validation_and_static_serving(client, verified_organizer):
    headers = auth_headers(verified_organizer["access_token"])
    event = client.post(
        "/api/v1/events",
        headers=headers,
        json=make_event_payload(cover_image_url=None),
    ).json()
    event_id = event["id"]

    # Valid PNG upload succeeds and is served at /uploads/...
    upload = client.post(
        f"/api/v1/events/{event_id}/cover",
        headers=headers,
        files={"file": ("banner.png", VALID_PNG, "image/png")},
    )
    assert upload.status_code == 200, upload.text
    cover_url = upload.json()["cover_image_url"]
    assert cover_url.startswith("/uploads/")
    assert cover_url.endswith(".png")

    static_resp = client.get(cover_url)
    assert static_resp.status_code == 200
    assert static_resp.content == VALID_PNG

    # Spoofed MIME type (plain text claiming to be PNG) rejected
    spoof = client.post(
        f"/api/v1/events/{event_id}/cover",
        headers=headers,
        files={"file": ("fake.png", b"not actually a png file", "image/png")},
    )
    assert spoof.status_code == 400

    # Unsupported format rejected
    unsupported = client.post(
        f"/api/v1/events/{event_id}/cover",
        headers=headers,
        files={"file": ("doc.svg", b"<svg></svg>", "image/svg+xml")},
    )
    assert unsupported.status_code == 400

    # Oversized upload rejected (test_env sets MAX_UPLOAD_SIZE_MB=1)
    too_big = VALID_PNG + (b"\x00" * (1024 * 1024 + 10))
    big_resp = client.post(
        f"/api/v1/events/{event_id}/cover",
        headers=headers,
        files={"file": ("huge.png", too_big, "image/png")},
    )
    assert big_resp.status_code == 413


def test_event_links_add_and_delete(client, verified_organizer):
    headers = auth_headers(verified_organizer["access_token"])
    event = client.post(
        "/api/v1/events",
        headers=headers,
        json=make_event_payload(links=[]),
    ).json()
    event_id = event["id"]

    add_resp = client.post(
        f"/api/v1/events/{event_id}/links",
        headers=headers,
        json={"label": "Discord Server", "url": "https://discord.gg/campusflow"},
    )
    assert add_resp.status_code == 201
    link_id = add_resp.json()["id"]

    detail = client.get(f"/api/v1/events/{event_id}").json()
    assert len(detail["links"]) == 1
    assert detail["links"][0]["label"] == "Discord Server"

    del_resp = client.delete(f"/api/v1/events/{event_id}/links/{link_id}", headers=headers)
    assert del_resp.status_code == 204
    assert client.get(f"/api/v1/events/{event_id}").json()["links"] == []
