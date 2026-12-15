"""Tyler's setup page: four steps, done from his phone, no accounts or keys to copy."""
from __future__ import annotations

import html
import time
from urllib.parse import quote

from .config import SECRET_FIELDS
from .pipeline import App

_CSS = """
body{font:17px/1.5 system-ui,sans-serif;margin:0;background:#0f0f10;color:#f2f2f2}
main{max-width:560px;margin:0 auto;padding:20px 16px 60px}
h1{font-size:26px;margin:8px 0 4px}p.lead{color:#aaa;margin-top:0}
.step{background:#1c1c1e;border-radius:16px;padding:16px 18px;margin:16px 0}
.step h2{font-size:18px;margin:0 0 6px;display:flex;gap:10px;align-items:center}
.n{width:28px;height:28px;border-radius:50%;background:#3a3a3c;display:inline-flex;align-items:center;justify-content:center;font-size:15px;flex:none}
.done .n{background:#30d158;color:#000}
.btn{display:inline-block;font:inherit;font-weight:600;border:0;border-radius:12px;padding:12px 18px;margin:8px 8px 0 0;background:#0a84ff;color:#fff;text-decoration:none;cursor:pointer}
.btn.quiet{background:#3a3a3c}.ok{color:#30d158}.dim{color:#999;font-size:14px}.warn{color:#ffb020}
code,.copy{font:14px ui-monospace,monospace;background:#000;border-radius:8px;padding:8px 10px;display:block;word-break:break-all;margin:8px 0}
textarea{font:inherit;width:100%;box-sizing:border-box;min-height:110px;border-radius:10px;border:1px solid #444;background:#000;color:#fff;padding:10px}
ol{padding-left:20px}li{margin:6px 0}.msg{background:#0b3d2e;padding:12px 14px;border-radius:12px}
label{display:block;margin-top:10px;color:#bbb;font-size:15px}
"""

_JS = """
function cp(id,b){navigator.clipboard.writeText(document.getElementById(id).textContent).then(()=>{b.textContent='Copied'})}
"""


def _link(url: str, text: str) -> str:
    return f'<a href="{html.escape(url)}" target="_blank" rel="noopener" style="color:#64d2ff">{html.escape(text)}</a>'


def _step(n: int, title: str, done: bool, body: str) -> str:
    mark = "✓" if done else str(n)
    return f'<section class="step{" done" if done else ""}"><h2><span class="n">{mark}</span>{html.escape(title)}</h2>{body}</section>'


def _account_step(app: App, platform: str) -> tuple[bool, str]:
    e = html.escape
    label = platform.title()
    acct = app.accounts.get(platform)
    if acct:
        who = f"@{e(acct['username'])}" if acct.get("username") else "your account"
        body = f'<div class="ok">Connected as {who}.</div>'
        if acct.get("expires_at") and acct["expires_at"] - time.time() < 3 * 86400:
            body += '<div class="warn">This login is about to expire. Connect it again.</div>'
        if not acct.get("from_env"):
            body += (f'<a class="btn quiet" href="/oauth/{platform}/start">Reconnect</a>'
                     f'<form method="post" action="/setup/disconnect/{platform}" style="display:inline">'
                     f'<button class="btn quiet">Disconnect</button></form>')
        return True, body
    if app.accounts.login_available(platform):
        return False, f'<a class="btn" href="/oauth/{platform}/start">Connect {label}</a>'
    return False, f'<div class="dim">{label} login is not switched on yet. Ask whoever set this up for you.</div>'


def render_setup(app: App, msg: str = "") -> str:
    e = html.escape
    s = app.s
    name = e(s.owner_name)
    out = [
        "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>Set up POV Pilot</title><style>{_CSS}</style><script>{_JS}</script><main>"
        f"<h1>Hey {name}.</h1><p class=lead>Four quick steps on your phone, then you never open this again. "
        "After that: shoot on your glasses, and say \"post it\" when they ask.</p>"
    ]
    if msg:
        out.append(f'<p class="msg">{e(msg)}</p>')
    if not app.brain.ready() or not app.accounts.login_available("instagram"):
        link = f"{s.public_base_url}/keys?key={s.token}"
        out.append(
            '<section class="step"><h2>One thing first</h2>'
            '<p class=dim>Whoever is helping you set this up needs to add a few keys. Send them this private link. '
            'It is also your own way back in, so keep it somewhere safe and do not post it anywhere.</p>'
            f'<span class="copy" id="kl">{e(link)}</span>'
            '<button class="btn quiet" onclick="cp(\'kl\',this)">Copy link</button></section>'
        )

    # 1. Instagram (+ Threads)
    ig_done, ig_body = _account_step(app, "instagram")
    ig_body = ('<p class=dim>Two things first. Your Instagram needs to be a Creator account (free): Instagram menu, '
               'Account type and tools, Switch to professional account. '
               + _link("https://help.instagram.com/502981923235522", "Instagram's instructions") + '.</p>'
               '<p class=dim>And accept the tester invite you were sent: Instagram menu, Website permissions, Apps and websites, '
               'Tester invites. ' + _link("https://www.instagram.com/accounts/manage_access/", "Or open it here") + '.</p>') + ig_body
    out.append(_step(1, "Connect Instagram", ig_done, ig_body))
    th_done, th_body = _account_step(app, "threads")
    out.append(_step(2, "Connect Threads (optional)", th_done, th_body))

    # 3. Shortcut
    upload_url = f"{s.public_base_url}/ingest?key={s.upload_token}"
    received = app.db.count()
    body = ("<p class=dim>This sends new glasses captures to your editor automatically. First check the Meta AI app: "
            "Glasses, Device settings, Media, Auto-import media is on. "
            + _link("https://www.meta.com/help/ai-glasses/1510723473009423/", "Meta's instructions") + ".</p>")
    if s.shortcut_url:
        body += (f'<a class="btn" href="{e(s.shortcut_url)}">Install the Shortcut</a>'
                 '<p class=dim>When it asks for your upload link, paste this:</p>')
    else:
        body += ("<ol><li>Open the <b>Shortcuts</b> app, tap <b>+</b>, name it <b>Send glasses captures</b>.</li>"
                 "<li>Add <b>Find Photos</b>. Filter: <b>Album is Meta AI</b> (or <b>Meta View</b>, whichever holds your glasses photos) "
                 "and <b>Date Added is in the last 2 days</b>.</li>"
                 "<li>Add <b>Repeat with Each</b>. Inside it add <b>Get Contents of URL</b>: paste the link below, "
                 "Method <b>POST</b>, Request Body <b>Form</b>, add a <b>File</b> field named <b>file</b> set to <b>Repeat Item</b>.</li>"
                 "<li><b>Automation</b> tab, <b>+</b>, <b>App</b>, choose <b>Meta AI</b>, <b>Is Closed</b>, <b>Run Immediately</b>, "
                 "pick your shortcut. Add a second one for <b>Charger, Is Connected</b>.</li>"
                 "<li>The first time it runs, tap <b>Always Allow</b>.</li></ol>"
                 "<p class=dim>" + _link("https://apps.apple.com/us/app/shortcuts/id915249334", "Get the Shortcuts app")
                 + " · " + _link("https://support.apple.com/guide/shortcuts/create-a-new-personal-automation-apdfbdbd7123/ios", "Apple's guide to automations") + "</p>"
                 "<p class=dim>Your upload link:</p>")
    body += (f'<span class="copy" id="up">{e(upload_url)}</span>'
             '<button class="btn quiet" onclick="cp(\'up\',this)">Copy link</button>')
    body += (f'<p class="ok">{received} capture{"" if received == 1 else "s"} received so far.</p>' if received
             else "<p class=dim>Nothing received yet. Take a photo on the glasses, put them in the case for a minute, then open and close the Meta AI app.</p>")
    out.append(_step(3, "Install the iPhone Shortcut", received > 0, body))

    # 4. WhatsApp
    owner = app.owner_number()
    if owner:
        body = (f'<div class="ok">Paired with the number ending {e(owner[-4:])}.</div>'
                '<p class=dim>Save the number as a contact called <b>Pilot</b>. In the Meta AI app go to Glasses, Device settings, '
                'Communication, and tap Connect next to WhatsApp ('
                + _link("https://www.meta.com/help/ai-glasses/647079267216457/", "Meta's instructions") + '). Turn on message announcements ('
                + _link("https://www.meta.com/help/ai-glasses/493802475697609/", "how") + '). '
                'Then try: "Hey Meta, message Pilot on WhatsApp", and say "what\'s pending".</p>')
    elif s.wa_business_number and s.wa_phone_number_id:
        code = app.pair_code()
        link = f"https://wa.me/{s.wa_business_number}?text={quote(f'Pair me {code}')}"
        body = ('<p class=dim>Your glasses read WhatsApp messages out loud and send your spoken replies. That is how you will approve posts.</p>'
                f'<a class="btn" href="{e(link)}">Open WhatsApp and pair</a>'
                f'<p class=dim>It opens a chat with a message already typed (<b>Pair me {code}</b>). Just hit send, then save the number as <b>Pilot</b>. '
                + _link("https://apps.apple.com/us/app/whatsapp-messenger/id310633997", "Get WhatsApp") + '</p>')
    else:
        body = '<div class="dim">WhatsApp is not switched on yet. Until then, approve posts from <a href="/" style="color:#64d2ff">your queue page</a>.</div>'
    out.append(_step(4, "Pair WhatsApp for voice", bool(owner), body))

    # 5. Voice
    voice = app.db.get_kv("voice") or {}
    body = ('<p class=dim>Optional, but this is what makes captions sound like you and not like a brand.</p>'
            '<form method="post" action="/setup/voice">'
            '<label>A line or two about you and what your account is about</label>'
            f'<textarea name="about" maxlength="2000">{e(voice.get("about", ""))}</textarea>'
            '<label>Paste 5 to 10 captions you have written that sound like you, one per line</label>'
            f'<textarea name="captions" maxlength="6000">{e(voice.get("captions", ""))}</textarea>'
            '<button class="btn">Save</button></form>')
    out.append(_step(5, "Teach it your voice", bool(voice.get("captions") or voice.get("about")), body))

    mode = "Practice mode is on: nothing is really posted yet." if s.dry_run else "Live: approved drafts are posted for real."
    out.append(f'<p class=dim>{e(mode)} <a href="/" style="color:#64d2ff">See your queue</a></p></main>')
    return "".join(out)


def render_claim(app: App) -> str:
    return (
        "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>POV Pilot</title><style>{_CSS}</style><main><h1>Your editor is live.</h1>"
        "<p class=lead>This server was just created and has no owner yet. Tap below to make it yours. "
        "Do this right away: whoever taps first owns it.</p>"
        '<form method="post" action="/claim"><button class="btn">Make it mine</button></form></main>'
    )


_KEY_LABELS = [
    ("Claude", [("anthropic_api_key", "Anthropic API key", "From console.anthropic.com. Billed to whoever owns the key.")]),
    ("Instagram login", [("ig_app_id", "Instagram app ID", ""), ("ig_app_secret", "Instagram app secret", "")]),
    ("Threads login (optional)", [("threads_app_id", "Threads app ID", ""), ("threads_app_secret", "Threads app secret", "")]),
    ("WhatsApp", [("wa_phone_number_id", "Phone number ID", ""), ("wa_access_token", "Permanent access token", ""),
                  ("wa_app_secret", "App secret", "The main app secret, used to check that messages really come from WhatsApp."),
                  ("wa_business_number", "The bot's phone number", "Digits only, with country code."),
                  ("wa_template_name", "Template name (optional)", "A utility template with one variable, for when the 24 hour window is closed.")]),
    ("Extras", [("owner_name", "First name", ""), ("shortcut_url", "iCloud link to a ready-made Shortcut (optional)", "")]),
]


def render_keys(app: App, msg: str = "") -> str:
    """The helper's page: everything that would otherwise be typed into a hosting dashboard."""
    e = html.escape
    s = app.s
    out = [
        "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>POV Pilot keys</title><style>{_CSS}input[type=text],input[type=password]{{font:inherit;width:100%;"
        "box-sizing:border-box;border-radius:10px;border:1px solid #444;background:#000;color:#fff;padding:10px}</style><main>"
        "<h1>Keys</h1><p class=lead>For whoever is setting this up. Leave a box empty to keep what is saved.</p>"
    ]
    if msg:
        out.append(f'<p class="msg">{e(msg)}</p>')
    out.append(
        '<section class="step"><h2>Paste these into the Meta developer app</h2>'
        f'<label>Instagram redirect URL</label><code>{e(s.public_base_url)}/oauth/instagram/callback</code>'
        f'<label>Threads redirect URL</label><code>{e(s.public_base_url)}/oauth/threads/callback</code>'
        f'<label>WhatsApp webhook URL</label><code>{e(s.public_base_url)}/webhooks/whatsapp</code>'
        f'<label>WhatsApp verify token</label><code>{e(s.wa_verify_token)}</code></section>'
    )
    out.append('<form method="post" action="/keys">')
    for title, fields in _KEY_LABELS:
        body = ""
        for key, label, hint in fields:
            current = getattr(s, key)
            secret = key in SECRET_FIELDS
            state = ' <span class="ok">saved</span>' if current else ""
            value = "" if secret else e(str(current))
            body += (f'<label>{e(label)}{state}</label>'
                     f'<input type="{"password" if secret else "text"}" name="{key}" value="{value}" autocomplete="off">')
            if hint:
                body += f'<div class="dim">{e(hint)}</div>'
        out.append(f'<section class="step"><h2>{e(title)}</h2>{body}</section>')
    out.append(
        '<section class="step"><h2>Going live</h2>'
        f'<label><input type="checkbox" name="live" {"" if s.dry_run else "checked"}> Post for real. Leave off to practise: everything works except the final post.</label>'
        f'<label><input type="checkbox" name="auto" {"checked" if s.autonomy == "auto" else ""}> Post strong drafts with no risk flags without asking first.</label></section>'
        '<button class="btn">Save</button></form>'
        '<p class=dim><a href="/setup" style="color:#64d2ff">Setup page</a> · <a href="/" style="color:#64d2ff">Queue</a></p></main>'
    )
    return "".join(out)
