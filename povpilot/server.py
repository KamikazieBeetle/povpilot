"""HTTP surface: phone upload, public media for Meta to fetch, WhatsApp webhook, dashboard."""
from __future__ import annotations

import hmac
import html
import json
import logging
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, Form, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse

from . import media, whatsapp
from .accounts import PLATFORMS, AccountError
from .config import KEY_FIELDS
from .pipeline import App
from .setup_page import render_claim, render_keys, render_setup

log = logging.getLogger("povpilot.server")

MAX_UPLOAD = 2 * 1024**3
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_-]{16,64}\.(mp4|jpg)$")
COOKIE = "povpilot"


def create_server(app: App, *, start_worker: bool = True) -> FastAPI:
    s = app.s

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if start_worker:
            app.start()
        yield
        if start_worker:
            app.stop()

    api = FastAPI(title="POV Pilot", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    def authed(request: Request) -> None:
        if not s.token:
            raise HTTPException(503, "This server has not been claimed yet. Open its home page first.")
        supplied = (
            request.headers.get("authorization", "").removeprefix("Bearer ").strip()
            or request.query_params.get("key", "")
            or request.cookies.get(COOKIE, "")
        )
        if not hmac.compare_digest(supplied.encode(), s.token.encode()):
            raise HTTPException(401, "Missing or wrong token.")

    def _secure(request: Request) -> bool:
        return s.public_base_url.startswith("https://") and request.url.hostname not in ("127.0.0.1", "localhost", "testserver")

    def upload_authed(request: Request) -> None:
        """The phone Shortcut uses an upload-only key that cannot open the dashboard."""
        supplied = request.query_params.get("key", "") or request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if s.token and supplied and hmac.compare_digest(supplied.encode(), s.upload_token.encode()):
            return
        authed(request)

    def page(request: Request, body: str, path: str) -> Response:
        """Serve a page; if the visitor arrived with ?key=, swap it for a cookie so the key leaves the address bar."""
        if request.query_params.get("key"):
            resp: Response = RedirectResponse(path, status_code=303)
            # Lax (not Strict) so the cookie survives the redirect back from Instagram's login page.
            resp.set_cookie(COOKIE, s.token, httponly=True, samesite="lax", secure=_secure(request), max_age=90 * 86400)
            return resp
        return HTMLResponse(body)

    @api.get("/healthz")
    def healthz():
        return {"ok": True}

    # ---- Ingest: the phone sends captures here --------------------------------
    @api.post("/ingest", dependencies=[Depends(upload_authed)])
    async def ingest(request: Request):
        ctype = request.headers.get("content-type", "")
        tmp_dir = s.data_dir / "tmp"
        tmp_dir.mkdir(exist_ok=True)
        results = []
        if ctype.startswith("multipart/form-data"):
            form = await request.form()
            uploads = [v for v in form.values() if hasattr(v, "filename") and v.filename]
            if not uploads:
                raise HTTPException(400, "No file in the form.")
            for up in uploads:
                suffix = Path(up.filename).suffix.lower()
                if not media.kind_for(up.filename):
                    results.append({"file": up.filename, "message": "Ignored: not a photo or video."})
                    continue
                tmp = tmp_dir / f"{secrets.token_hex(8)}{suffix}"
                size = 0
                with tmp.open("wb") as f:
                    while chunk := await up.read(1 << 20):
                        size += len(chunk)
                        if size > MAX_UPLOAD:
                            tmp.unlink(missing_ok=True)
                            raise HTTPException(413, "File too large.")
                        f.write(chunk)
                row, msg = app.ingest(tmp, move=True)
                results.append({"file": up.filename, "id": row and row["id"], "message": msg})
        else:
            name = request.query_params.get("filename") or request.headers.get("x-filename") or ""
            if not media.kind_for(name):
                ext = {"image/jpeg": ".jpg", "image/heic": ".heic", "image/png": ".png",
                       "video/mp4": ".mp4", "video/quicktime": ".mov"}.get(ctype.split(";")[0].strip())
                if not ext:
                    raise HTTPException(400, "Send multipart form data, or a raw body with ?filename=clip.mp4")
                name = "upload" + ext
            tmp = tmp_dir / f"{secrets.token_hex(8)}{Path(name).suffix.lower()}"
            size = 0
            with tmp.open("wb") as f:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_UPLOAD:
                        tmp.unlink(missing_ok=True)
                        raise HTTPException(413, "File too large.")
                    f.write(chunk)
            if size == 0:
                tmp.unlink(missing_ok=True)
                raise HTTPException(400, "Empty upload.")
            row, msg = app.ingest(tmp, move=True)
            results.append({"file": name, "id": row and row["id"], "message": msg})
        return {"results": results}

    # ---- Public media: Instagram and Threads download from here ----------------
    @api.get("/media/{name}")
    def public_media(name: str):
        # Names are 24 random bytes, exist only while a publish is in flight.
        if not _SAFE_NAME.match(name):
            raise HTTPException(404)
        path = s.public_dir / name
        if not path.is_file():
            raise HTTPException(404)
        return FileResponse(path)

    # ---- Commands --------------------------------------------------------------
    @api.post("/api/command", dependencies=[Depends(authed)])
    async def command(request: Request):
        body = await request.json()
        return {"reply": app.handle_text(str(body.get("text", "")))}

    @api.get("/api/posts", dependencies=[Depends(authed)])
    def posts(status: str | None = None):
        return {"posts": app.db.list(status)}

    # ---- WhatsApp webhook ------------------------------------------------------
    @api.get("/webhooks/whatsapp")
    def wa_verify(request: Request):
        q = request.query_params
        if s.wa_verify_token and q.get("hub.mode") == "subscribe" and hmac.compare_digest(
            q.get("hub.verify_token", ""), s.wa_verify_token
        ):
            return PlainTextResponse(q.get("hub.challenge", ""))
        raise HTTPException(403)

    def _wa_handle(text: str) -> None:
        try:
            reply = app.handle_text(text)
        except Exception:  # noqa: BLE001
            log.exception("Command failed")
            reply = "Something went wrong on my side. Try again in a minute."
        app.notifier.send(reply)

    @api.post("/webhooks/whatsapp")
    async def wa_receive(request: Request, background: BackgroundTasks):
        body = await request.body()
        if not whatsapp.verify_signature(s.wa_app_secret, body, request.headers.get("x-hub-signature-256")):
            raise HTTPException(403, "Bad signature.")
        try:
            payload = json.loads(body)
        except ValueError:
            raise HTTPException(400) from None
        for sender, text in whatsapp.extract_messages(payload):
            owner = app.owner_number()
            # Only Tyler's own number can drive the queue.
            if owner and sender == owner:
                background.add_task(_wa_handle, text)
            elif app.try_pair(sender, text):
                background.add_task(
                    app.notifier.send,
                    "You're paired. Save this number as Pilot. I'll message you when a draft is ready, "
                    "and you can ask what's pending any time.",
                )
            else:
                log.warning("Ignored WhatsApp message from an unknown number")
        return {"ok": True}

    # ---- Dashboard -------------------------------------------------------------
    @api.get("/thumb/{name}", dependencies=[Depends(authed)])
    def thumb(name: str):
        if not re.match(r"^[A-Za-z0-9_-]{16,64}\.jpg$", name):
            raise HTTPException(404)
        path = s.thumbs_dir / name
        if not path.is_file():
            raise HTTPException(404)
        return FileResponse(path)

    @api.post("/claim")
    def claim(request: Request):
        try:
            token = app.claim()
        except PermissionError:
            raise HTTPException(403, "This server already has an owner.") from None
        resp = RedirectResponse("/setup?msg=" + "This+server+is+yours.+Save+your+private+link+below.", status_code=303)
        resp.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=_secure(request), max_age=90 * 86400)
        return resp

    @api.get("/keys", response_class=HTMLResponse)
    def keys_page(request: Request, msg: str = ""):
        authed(request)
        return page(request, render_keys(app, msg), "/keys")

    @api.post("/keys", dependencies=[Depends(authed)])
    async def keys_save(request: Request):
        form = await request.form()
        values = {k: str(form.get(k, "")).strip() for k in KEY_FIELDS if k not in ("dry_run", "autonomy")}
        values["dry_run"] = form.get("live") != "on"
        values["autonomy"] = "auto" if form.get("auto") == "on" else "approve"
        app.save_keys(values)
        return _back("Saved.", "/keys")

    @api.get("/", response_class=HTMLResponse)
    def dashboard(request: Request, msg: str = ""):
        if not app.claimed():
            return HTMLResponse(render_claim(app))
        authed(request)
        return page(request, _render_dashboard(app, msg), "/")

    def _back(msg: str, to: str = "/") -> Response:
        from urllib.parse import quote
        return RedirectResponse(f"{to}?msg={quote(msg)}", status_code=303)

    # ---- Tyler's setup page and account logins ----------------------------------
    @api.get("/setup", response_class=HTMLResponse)
    def setup(request: Request, msg: str = ""):
        if not app.claimed():
            return HTMLResponse(render_claim(app))
        authed(request)
        return page(request, render_setup(app, msg), "/setup")

    @api.get("/oauth/{platform}/start", dependencies=[Depends(authed)])
    def oauth_start(platform: str):
        try:
            return RedirectResponse(app.accounts.authorize_url(platform), status_code=303)
        except AccountError as e:
            return _back(str(e), "/setup")

    @api.get("/oauth/{platform}/callback")
    def oauth_callback(platform: str, code: str = "", state: str = "", error_description: str = ""):
        # No cookie check here: the single-use `state` value proves this login began on our setup page.
        if platform not in PLATFORMS:
            raise HTTPException(404)
        if not code:
            return _back(error_description or "The login was cancelled.", "/setup")
        try:
            acct = app.accounts.complete(platform, code, state)
        except AccountError as e:
            return _back(f"Could not connect {platform.title()}: {e}", "/setup")
        except Exception:  # noqa: BLE001
            log.exception("OAuth callback failed")
            return _back(f"Could not connect {platform.title()}. Try again.", "/setup")
        who = f" as @{acct['username']}" if acct.get("username") else ""
        return _back(f"{platform.title()} connected{who}.", "/setup")

    @api.post("/setup/disconnect/{platform}", dependencies=[Depends(authed)])
    def setup_disconnect(platform: str):
        if platform not in PLATFORMS:
            raise HTTPException(404)
        app.accounts.disconnect(platform)
        return _back(f"{platform.title()} disconnected.", "/setup")

    @api.post("/setup/voice", dependencies=[Depends(authed)])
    def setup_voice(about: str = Form(""), captions: str = Form("")):
        app.db.set_kv("voice", {"about": about[:2000], "captions": captions[:6000]})
        return _back("Saved. New drafts will use this.", "/setup")

    @api.post("/ui/approve/{pid}", dependencies=[Depends(authed)])
    def ui_approve(pid: int):
        return _back(app.approve(pid))

    @api.post("/ui/reject/{pid}", dependencies=[Depends(authed)])
    def ui_reject(pid: int):
        return _back(app.reject(pid))

    @api.post("/ui/revise/{pid}", dependencies=[Depends(authed)])
    def ui_revise(pid: int, instruction: str = Form(...)):
        return _back(app.revise(pid, instruction))

    @api.post("/ui/command", dependencies=[Depends(authed)])
    def ui_command(text: str = Form(...)):
        return _back(app.handle_text(text))

    return api


_CSS = """
body{font:16px/1.45 system-ui,sans-serif;margin:0;background:#111;color:#eee}
main{max-width:720px;margin:0 auto;padding:16px}
h1{font-size:20px}h2{font-size:15px;color:#aaa;margin-top:28px;text-transform:uppercase;letter-spacing:.05em}
.card{background:#1c1c1e;border-radius:14px;padding:14px;margin:12px 0;display:flex;gap:14px}
.card img{width:110px;height:146px;object-fit:cover;border-radius:10px;background:#333;flex:none}
.cap{white-space:pre-wrap;margin:6px 0}.meta{color:#999;font-size:13px}.flag{color:#ffb020;font-size:14px}
.err{color:#ff6b6b;font-size:14px}.msg{background:#0b3d2e;padding:10px 14px;border-radius:10px}
form{display:inline}button{font:inherit;border:0;border-radius:9px;padding:8px 16px;margin:4px 4px 0 0;cursor:pointer}
.go{background:#30d158;color:#000}.no{background:#3a3a3c;color:#fff}
input[type=text]{font:inherit;padding:8px;border-radius:9px;border:1px solid #444;background:#000;color:#fff;width:60%}
a{color:#64d2ff}
"""


def _card(p: dict, actions: bool) -> str:
    e = html.escape
    d = p["draft"] or {}
    img = f'<img src="/thumb/{e(p["thumb_name"])}" alt="">' if p["thumb_name"] else '<img alt="">'
    parts = [f'<div class="meta">#{p["id"]} · {e(p["kind"])} · {e(d.get("format", ""))} · score {e(str(d.get("score", "")))} · {e(p["status"])}</div>']
    if d.get("summary"):
        parts.append(f'<div>{e(d["summary"])}</div>')
    if d.get("caption"):
        parts.append(f'<div class="cap">{e(d["caption"])}</div>')
    for flag in d.get("risk_flags", []):
        parts.append(f'<div class="flag">Check first: {e(flag)}</div>')
    if p["error"]:
        parts.append(f'<div class="err">{e(p["error"])}</div>')
    for platform, r in (p["results"] or {}).items():
        link = r.get("permalink")
        parts.append(f'<div class="meta">{e(platform)}: ' + (f'<a href="{e(link)}">view post</a>' if link else e(str(r.get("id")))) + "</div>")
    if actions:
        parts.append(
            f'<form method="post" action="/ui/approve/{p["id"]}"><button class="go">Post it</button></form>'
            f'<form method="post" action="/ui/reject/{p["id"]}"><button class="no">Skip</button></form>'
            f'<form method="post" action="/ui/revise/{p["id"]}"><div><input type="text" name="instruction" '
            f'placeholder="Change something, e.g. make it shorter" required> <button class="no">Revise</button></div></form>'
        )
    return f'<div class="card">{img}<div>{"".join(parts)}</div></div>'


def _render_dashboard(app: App, msg: str) -> str:
    rows = app.db.list(limit=60)
    pending = [p for p in rows if p["status"] == "pending"]
    working = [p for p in rows if p["status"] in ("new", "drafting", "approved", "publishing")]
    done = [p for p in rows if p["status"] in ("posted", "failed", "skipped", "rejected")][:20]
    mode = "DRY RUN, nothing is really posted" if app.s.dry_run else f"live, {app.s.autonomy} mode"
    out = [f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
           f"<title>POV Pilot</title><style>{_CSS}</style><main><h1>POV Pilot</h1><div class=meta>{html.escape(mode)}</div>"]
    if msg:
        out.append(f'<p class="msg">{html.escape(msg)}</p>')
    out.append('<form method="post" action="/ui/command"><input type="text" name="text" placeholder="Type what you would say: post it, skip it, what\'s pending"> <button class="no">Send</button></form>')
    out.append(f"<h2>Waiting on you ({len(pending)})</h2>" + ("".join(_card(p, True) for p in pending) or "<p class=meta>Nothing waiting.</p>"))
    if working:
        out.append(f"<h2>In progress ({len(working)})</h2>" + "".join(_card(p, False) for p in working))
    out.append("<h2>Recent</h2>" + ("".join(_card(p, False) for p in done) or "<p class=meta>Nothing yet.</p>"))
    out.append('<p class=meta><a href="/setup">Setup page</a></p></main>')
    return "".join(out)
