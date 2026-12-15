import hashlib
import hmac
import json

import httpx
from fastapi.testclient import TestClient

from povpilot.publishers import InstagramPublisher, PublishError, ThreadsPublisher
from povpilot.server import create_server
from povpilot.whatsapp import WhatsAppNotifier

AUTH = {"Authorization": "Bearer secret-token"}


def client(app):
    return TestClient(create_server(app, start_worker=False), follow_redirects=False)


def test_auth_required(app):
    c = client(app)
    assert c.post("/ingest").status_code == 401
    assert c.get("/").status_code == 401
    assert c.get("/api/posts", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert c.get("/healthz").status_code == 200


def test_ingest_multipart_and_raw(app, samples):
    c = client(app)
    with samples["photo"].open("rb") as f:
        r = c.post("/ingest", headers=AUTH, files={"file": ("IMG_1.jpg", f, "image/jpeg")})
    assert r.json()["results"][0]["message"] == "Queued."
    r = c.post("/ingest?filename=clip.mp4", headers=AUTH, content=samples["video"].read_bytes())
    assert r.json()["results"][0]["id"] == 2
    r = c.post("/ingest?filename=notes.txt", headers={**AUTH, "content-type": "text/plain"}, content=b"hi")
    assert r.status_code == 400


def test_dashboard_and_actions(app, samples):
    c = client(app)
    app.ingest(samples["photo"])
    while app.run_once():
        pass
    r = c.get("/?key=secret-token")
    assert r.status_code == 303 and "povpilot" in r.headers["set-cookie"]
    c.cookies.set("povpilot", "secret-token")
    page = c.get("/").text
    assert "Waiting on you (1)" in page and "demo caption" in page
    assert c.post("/ui/approve/1").status_code == 303
    assert app.db.get(1)["status"] == "approved"
    assert c.post("/api/command", json={"text": "what's pending"}).json()["reply"] == "Nothing is waiting on you."


def test_public_media_is_locked_down(app):
    c = client(app)
    assert c.get("/media/..%2Fpovpilot.db").status_code == 404
    assert c.get("/media/short.mp4").status_code == 404
    name = "a" * 32 + ".mp4"
    (app.s.public_dir / name).write_bytes(b"x")
    assert c.get(f"/media/{name}").status_code == 200


def _signed(body: bytes) -> dict:
    return {"x-hub-signature-256": "sha256=" + hmac.new(b"appsecret", body, hashlib.sha256).hexdigest(),
            "content-type": "application/json"}


def _wa(sender, text):
    return json.dumps({"entry": [{"changes": [{"value": {"messages": [{"from": sender, "type": "text", "text": {"body": text}}]}}]}]}).encode()


def test_whatsapp_webhook(app, samples):
    c = client(app)
    assert c.get("/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=verify&hub.challenge=42").text == "42"
    assert c.get("/webhooks/whatsapp?hub.mode=subscribe&hub.verify_token=bad&hub.challenge=42").status_code == 403
    app.ingest(samples["photo"])
    while app.run_once():
        pass
    body = _wa("15550001111", "post it")
    assert c.post("/webhooks/whatsapp", content=body, headers={"content-type": "application/json"}).status_code == 403
    # A stranger cannot approve.
    stranger = _wa("19998887777", "post it")
    assert c.post("/webhooks/whatsapp", content=stranger, headers=_signed(stranger)).status_code == 200
    assert app.db.get(1)["status"] == "pending"
    assert c.post("/webhooks/whatsapp", content=body, headers=_signed(body)).status_code == 200
    assert app.db.get(1)["status"] == "approved"
    assert "Posting draft 1" in app.notifier.sent[-1]


def test_instagram_reel_flow():
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((req.method, req.url.path, dict(httpx.QueryParams(req.content.decode())) if req.method == "POST" else dict(req.url.params)))
        if req.url.path.endswith("/media"):
            return httpx.Response(200, json={"id": "c1"})
        if req.url.path.endswith("/c1"):
            return httpx.Response(200, json={"status_code": "FINISHED"})
        if req.url.path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": "m1"})
        return httpx.Response(200, json={"permalink": "https://instagram.com/reel/x"})

    pub = InstagramPublisher("https://graph.instagram.com", "v25.0", "123", "tok", httpx.Client(transport=httpx.MockTransport(handler)))
    out = pub.publish(kind="video", fmt="reel", media_url="https://e/x.mp4", caption="hi", threads_text="", alt_text="")
    assert out == {"id": "m1", "permalink": "https://instagram.com/reel/x"}
    assert seen[0][1] == "/v25.0/123/media" and seen[0][2]["media_type"] == "REELS" and seen[0][2]["video_url"] == "https://e/x.mp4"
    assert seen[2][2]["creation_id"] == "c1"


def test_instagram_error_surfaces():
    def handler(req):
        return httpx.Response(400, json={"error": {"message": "Invalid OAuth access token"}})

    pub = InstagramPublisher("https://graph.instagram.com", "v25.0", "123", "tok", httpx.Client(transport=httpx.MockTransport(handler)))
    try:
        pub.publish(kind="photo", fmt="photo", media_url="u", caption="c", threads_text="", alt_text="a")
    except PublishError as e:
        assert "OAuth" in str(e)
    else:
        raise AssertionError("expected PublishError")


def test_threads_photo_flow():
    paths = []

    def handler(req):
        paths.append(req.url.path)
        if req.url.path.endswith("/threads"):
            assert b"media_type=IMAGE" in req.content
            return httpx.Response(200, json={"id": "t1"})
        if req.url.path.endswith("/t1"):
            return httpx.Response(200, json={"status": "FINISHED"})
        if req.url.path.endswith("/threads_publish"):
            return httpx.Response(200, json={"id": "p1"})
        return httpx.Response(200, json={"permalink": "https://threads.net/p"})

    pub = ThreadsPublisher("9", "tok", httpx.Client(transport=httpx.MockTransport(handler)))
    assert pub.publish(kind="photo", fmt="photo", media_url="u", caption="c", threads_text="t", alt_text="a")["id"] == "p1"
    assert paths[0] == "/v1.0/9/threads"


def test_whatsapp_falls_back_to_template():
    kinds = []

    def handler(req):
        body = json.loads(req.content)
        kinds.append(body["type"])
        return httpx.Response(400 if body["type"] == "text" else 200, json={})

    n = WhatsAppNotifier("pn", "tok", "1555", template="draft_ready", client=httpx.Client(transport=httpx.MockTransport(handler)))
    n.send("Draft 1 ready")
    assert kinds == ["text", "template"]
