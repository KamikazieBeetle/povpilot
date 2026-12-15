"""A fresh one-click deploy: no environment variables, first visitor claims it, keys are added in the browser."""
from fastapi.testclient import TestClient

from povpilot.brain import ClaudeBrain
from povpilot.config import Settings
from povpilot.pipeline import build_app
from povpilot.server import create_server


def fresh(tmp_path):
    s = Settings(data_dir=tmp_path / "data", public_base_url="https://pilot.example", voice_file=tmp_path / "v.md")
    app = build_app(s)
    return app, TestClient(create_server(app, start_worker=False), follow_redirects=False)


def test_claim_then_locked(tmp_path):
    app, c = fresh(tmp_path)
    assert "Make it mine" in c.get("/").text
    assert c.get("/api/posts").status_code == 503
    r = c.post("/claim")
    assert r.status_code == 303 and "povpilot=" in r.headers["set-cookie"]
    token = app.s.token
    assert len(token) > 30

    stranger = TestClient(create_server(app, start_worker=False), follow_redirects=False)
    assert stranger.post("/claim").status_code == 403
    assert stranger.get("/").status_code == 401
    assert stranger.get("/keys").status_code == 401

    c.cookies.set("povpilot", token)
    page = c.get("/setup").text
    assert "One thing first" in page and f"/keys?key={token}" in page

    # The owner survives a restart: the token lives on the disk.
    again = build_app(Settings(data_dir=tmp_path / "data", public_base_url="https://pilot.example"))
    assert again.s.token == token and again.s.wa_verify_token == app.s.wa_verify_token


def test_keys_page_configures_everything(tmp_path, samples, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    app, c = fresh(tmp_path)
    c.post("/claim")
    c.cookies.set("povpilot", app.s.token)
    assert isinstance(app.brain, ClaudeBrain) and not app.brain.ready()

    # Captures wait in the queue instead of failing while there is no Claude key.
    app.ingest(samples["photo"])
    assert app.run_once() is False and app.db.get(1)["status"] == "new"

    page = c.get("/keys").text
    assert "https://pilot.example/webhooks/whatsapp" in page and app.s.wa_verify_token in page
    r = c.post("/keys", data={"anthropic_api_key": "sk-ant-test", "ig_app_id": "42", "ig_app_secret": "s3",
                              "wa_business_number": "+1 (555) 999-0000", "live": "on"})
    assert r.status_code == 303
    assert app.brain.ready() and app.brain.client.api_key == "sk-ant-test"
    assert app.s.ig_app_id == "42" and app.s.wa_business_number == "15559990000" and app.s.dry_run is False
    assert app.accounts.login_available("instagram")

    page = c.get("/keys").text
    assert "sk-ant-test" not in page and "s3" not in page.replace("s3\"", "")  # secrets are never echoed back
    # Saving again with blanks keeps secrets, and unticking "live" goes back to practice mode.
    c.post("/keys", data={"owner_name": "Ty"})
    assert app.s.anthropic_api_key == "sk-ant-test" and app.s.dry_run is True and app.s.owner_name == "Ty"

    again = build_app(Settings(data_dir=tmp_path / "data", public_base_url="https://pilot.example"))
    assert again.s.anthropic_api_key == "sk-ant-test" and again.s.ig_app_secret == "s3"
