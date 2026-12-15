"""The hosted setup: Tyler connects accounts by login, pairs WhatsApp, and the server keeps tokens fresh."""
import hashlib
import hmac
import json
import time
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient

from povpilot.accounts import Accounts
from povpilot.publishers import InstagramPublisher, build_publishers
from povpilot.server import create_server


def meta(calls):
    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.host, req.url.path, dict(req.url.params), req.content.decode()))
        path = req.url.path
        if path == "/oauth/access_token":
            return httpx.Response(200, json={"access_token": "short", "user_id": 111})
        if path == "/access_token":
            return httpx.Response(200, json={"access_token": "long-1", "expires_in": 5184000})
        if path == "/refresh_access_token":
            return httpx.Response(200, json={"access_token": "long-2", "expires_in": 5184000})
        if path == "/me":
            return httpx.Response(200, json={"user_id": "17841400000", "username": "tyler"})
        return httpx.Response(404, json={"error": {"message": "nope"}})
    return handler


def wire(app, calls):
    app.s.ig_app_id, app.s.ig_app_secret = "app123", "shh"
    app.accounts = Accounts(app.s, app.db, httpx.Client(transport=httpx.MockTransport(meta(calls))))
    c = TestClient(create_server(app, start_worker=False), follow_redirects=False)
    c.cookies.set("povpilot", "secret-token")
    return c


def test_instagram_login_round_trip(app):
    calls = []
    c = wire(app, calls)
    assert "Connect Instagram" in c.get("/setup").text
    r = c.get("/oauth/instagram/start")
    url = urlparse(r.headers["location"])
    q = parse_qs(url.query)
    assert url.netloc == "www.instagram.com" and q["client_id"] == ["app123"]
    assert q["redirect_uri"] == ["https://example.test/oauth/instagram/callback"]
    assert "instagram_business_content_publish" in q["scope"][0]
    state = q["state"][0]

    # The callback arrives from Instagram without our cookie; state alone must be enough.
    anon = TestClient(create_server(app, start_worker=False), follow_redirects=False)
    r = anon.get(f"/oauth/instagram/callback?code=abc%23_&state={state}")
    assert r.status_code == 303 and "connected" in r.headers["location"]
    acct = app.accounts.get("instagram")
    assert acct["token"] == "long-1" and acct["user_id"] == "17841400000" and acct["username"] == "tyler"
    assert "code=abc&" in calls[0][4] + "&" and "client_secret=shh" in calls[0][4]
    assert "Connected as @tyler" in c.get("/setup").text

    # State is single use.
    r = anon.get(f"/oauth/instagram/callback?code=abc&state={state}")
    assert "expired" in r.headers["location"]


def test_callback_rejects_unknown_state(app):
    c = wire(app, [])
    r = c.get("/oauth/instagram/callback?code=abc&state=forged")
    assert "expired" in r.headers["location"] and app.accounts.get("instagram") is None


def test_tokens_renew_before_expiry(app):
    calls = []
    wire(app, calls)
    now = time.time()
    app.db.set_kv("account:instagram", {"user_id": "1", "username": "t", "token": "long-1",
                                        "expires_at": now + 30 * 86400, "refreshed_at": now - 30 * 86400})
    assert app.accounts.refresh_due(now) == []           # plenty of time left
    assert app.accounts.refresh_due(now + 52 * 86400) == ["instagram"]
    assert app.accounts.get("instagram")["token"] == "long-2"
    assert calls[-1][3]["grant_type"] == "ig_refresh_token"


def test_publishers_follow_connected_account(app):
    wire(app, [])
    app.s.dry_run = False
    assert build_publishers(app.s, app.accounts) == []
    app.db.set_kv("account:instagram", {"user_id": "9", "token": "tok", "username": "t", "expires_at": None})
    pubs = build_publishers(app.s, app.accounts)
    assert isinstance(pubs[0], InstagramPublisher) and pubs[0].user_id == "9"


def test_upload_key_can_upload_but_not_browse(app, samples):
    c = TestClient(create_server(app, start_worker=False), follow_redirects=False)
    key = app.s.upload_token
    assert key and key != app.s.token
    with samples["photo"].open("rb") as f:
        r = c.post(f"/ingest?key={key}", files={"file": ("a.jpg", f, "image/jpeg")})
    assert r.status_code == 200
    assert c.get(f"/?key={key}").status_code == 401
    assert c.get(f"/setup?key={key}").status_code == 401
    assert c.get(f"/api/posts?key={key}").status_code == 401


def _send(c, sender, text):
    body = json.dumps({"entry": [{"changes": [{"value": {"messages": [{"from": sender, "type": "text", "text": {"body": text}}]}}]}]}).encode()
    sig = "sha256=" + hmac.new(b"appsecret", body, hashlib.sha256).hexdigest()
    return c.post("/webhooks/whatsapp", content=body, headers={"x-hub-signature-256": sig, "content-type": "application/json"})


def test_whatsapp_pairing(app, samples):
    app.s.wa_owner_number = ""
    app.s.wa_business_number, app.s.wa_phone_number_id = "15559990000", "pn"
    c = wire(app, [])
    page = c.get("/setup").text
    code = app.pair_code()
    assert f"wa.me/15559990000?text=Pair%20me%20{code}" in page

    app.ingest(samples["photo"])
    while app.run_once():
        pass
    _send(c, "19998887777", "post it")                    # stranger, no code
    assert app.owner_number() == "" and app.db.get(1)["status"] == "pending"
    _send(c, "15550001111", f"Pair me {code}")
    assert app.owner_number() == "15550001111"
    assert "paired" in app.notifier.sent[-1].lower()
    _send(c, "19998887777", f"Pair me {code}")            # code is spent
    assert app.owner_number() == "15550001111"
    _send(c, "15550001111", "post it")
    assert app.db.get(1)["status"] == "approved"
    assert "ending 1111" in c.get("/setup").text


def test_pair_code_rotates_after_guessing(app):
    app.s.wa_owner_number = ""
    code = app.pair_code()
    for _ in range(10):
        app.try_pair("1999", "Pair me 000000" if code != "000000" else "Pair me 111111")
    assert app.pair_code() != code or app.db.get_kv("wa_pair_misses") == 0


def test_voice_saved_from_setup_page_reaches_the_editor(app, samples):
    c = wire(app, [])
    r = c.post("/setup/voice", data={"about": "I fix old motorcycles", "captions": "she runs.\nbarely."})
    assert r.status_code == 303
    profile = app.voice_profile()
    assert "old motorcycles" in profile and "she runs." in profile
    assert "old motorcycles" in c.get("/setup").text


def test_setup_page_escapes_input(app):
    c = wire(app, [])
    c.post("/setup/voice", data={"about": "</textarea><script>alert(1)</script>", "captions": ""})
    assert "<script>alert(1)" not in c.get("/setup").text


def test_no_account_gives_a_clear_failure(app, samples):
    wire(app, [])
    app.s.dry_run = False
    app.publishers = lambda: build_publishers(app.s, app.accounts)
    app.ingest(samples["photo"])
    while app.run_once():
        pass
    app.approve(1)
    while app.run_once():
        pass
    assert app.db.get(1)["status"] == "failed" and "setup page" in app.db.get(1)["error"]
