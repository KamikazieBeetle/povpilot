"""Connected Instagram and Threads accounts.

Tyler taps "Connect Instagram", logs in on Meta's own page, and comes back.
We exchange the code for a long-lived token (about 60 days), store it, and
renew it in the background so nobody has to think about it again.
"""
from __future__ import annotations

import logging
import secrets
import time
from typing import Any
from urllib.parse import urlencode

import httpx

from .config import Settings
from .db import DB

log = logging.getLogger("povpilot.accounts")

STATE_TTL = 15 * 60
REFRESH_WHEN_LEFT = 10 * 86400     # renew once fewer than 10 days remain
REFRESH_MIN_AGE = 24 * 3600        # Meta only refreshes tokens at least a day old

PLATFORMS: dict[str, dict[str, str]] = {
    "instagram": {
        "authorize": "https://www.instagram.com/oauth/authorize",
        "token": "https://api.instagram.com/oauth/access_token",
        "graph": "https://graph.instagram.com",
        "scope": "instagram_business_basic,instagram_business_content_publish",
        "exchange_grant": "ig_exchange_token",
        "refresh_grant": "ig_refresh_token",
        "me_fields": "user_id,username",
    },
    "threads": {
        "authorize": "https://threads.net/oauth/authorize",
        "token": "https://graph.threads.net/oauth/access_token",
        "graph": "https://graph.threads.net",
        "scope": "threads_basic,threads_content_publish",
        "exchange_grant": "th_exchange_token",
        "refresh_grant": "th_refresh_token",
        "me_fields": "id,username",
    },
}


class AccountError(RuntimeError):
    pass


def _json(resp: httpx.Response) -> dict[str, Any]:
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code >= 400 or "error" in data or "error_type" in data:
        err = data.get("error")
        msg = (err.get("message") if isinstance(err, dict) else err) or data.get("error_message") or f"HTTP {resp.status_code}"
        raise AccountError(str(msg))
    return data


class Accounts:
    def __init__(self, settings: Settings, db: DB, client: httpx.Client | None = None):
        self.s, self.db = settings, db
        self.http = client or httpx.Client(timeout=30)

    # ---- configuration ------------------------------------------------------
    def _app(self, platform: str) -> tuple[str, str]:
        if platform == "instagram":
            return self.s.ig_app_id, self.s.ig_app_secret
        return self.s.threads_app_id, self.s.threads_app_secret

    def login_available(self, platform: str) -> bool:
        return all(self._app(platform)) and self.s.public_base_url.startswith("https://")

    def redirect_uri(self, platform: str) -> str:
        return f"{self.s.public_base_url}/oauth/{platform}/callback"

    # ---- reading ------------------------------------------------------------
    def get(self, platform: str) -> dict[str, Any] | None:
        """The connected account, or one configured by hand in the environment."""
        acct = self.db.get_kv(f"account:{platform}")
        if acct:
            return acct
        uid, tok = (
            (self.s.ig_user_id, self.s.ig_access_token) if platform == "instagram"
            else (self.s.threads_user_id, self.s.threads_access_token)
        )
        if uid and tok:
            return {"user_id": uid, "token": tok, "username": "", "expires_at": None, "from_env": True}
        return None

    def disconnect(self, platform: str) -> None:
        self.db.del_kv(f"account:{platform}")

    # ---- login flow ---------------------------------------------------------
    def authorize_url(self, platform: str) -> str:
        if platform not in PLATFORMS:
            raise AccountError("Unknown platform.")
        if not self.login_available(platform):
            raise AccountError(f"{platform.title()} login is not set up on the server yet.")
        state = secrets.token_urlsafe(24)
        self.db.set_kv(f"oauth_state:{state}", {"platform": platform, "at": time.time()})
        app_id, _ = self._app(platform)
        return PLATFORMS[platform]["authorize"] + "?" + urlencode({
            "client_id": app_id, "redirect_uri": self.redirect_uri(platform),
            "response_type": "code", "scope": PLATFORMS[platform]["scope"], "state": state,
        })

    def complete(self, platform: str, code: str, state: str) -> dict[str, Any]:
        """Finish the login. `state` proves the request started from our setup page."""
        saved = self.db.del_kv(f"oauth_state:{state}") if state else None
        if not saved or saved.get("platform") != platform or time.time() - saved.get("at", 0) > STATE_TTL:
            raise AccountError("That login link expired. Go back to the setup page and try again.")
        cfg = PLATFORMS[platform]
        app_id, app_secret = self._app(platform)
        short = _json(self.http.post(cfg["token"], data={
            "client_id": app_id, "client_secret": app_secret, "grant_type": "authorization_code",
            "redirect_uri": self.redirect_uri(platform), "code": code.split("#")[0],
        }))
        if isinstance(short.get("data"), list) and short["data"]:  # Instagram sometimes wraps the result
            short = short["data"][0]
        long = _json(self.http.get(f"{cfg['graph']}/access_token", params={
            "grant_type": cfg["exchange_grant"], "client_secret": app_secret, "access_token": short["access_token"],
        }))
        token = long["access_token"]
        me = _json(self.http.get(f"{cfg['graph']}/me", params={"fields": cfg["me_fields"], "access_token": token}))
        acct = {
            "user_id": str(me.get("user_id") or me.get("id") or short.get("user_id")),
            "username": me.get("username", ""),
            "token": token,
            "expires_at": time.time() + float(long.get("expires_in", 60 * 86400)),
            "refreshed_at": time.time(),
        }
        self.db.set_kv(f"account:{platform}", acct)
        return acct

    # ---- upkeep -------------------------------------------------------------
    def refresh_due(self, now: float | None = None) -> list[str]:
        """Renew any stored token that is getting close to expiry. Returns what was renewed."""
        now = now or time.time()
        renewed = []
        for platform, cfg in PLATFORMS.items():
            acct = self.db.get_kv(f"account:{platform}")
            if not acct or not acct.get("expires_at"):
                continue
            if acct["expires_at"] - now > REFRESH_WHEN_LEFT or now - acct.get("refreshed_at", 0) < REFRESH_MIN_AGE:
                continue
            try:
                data = _json(self.http.get(f"{cfg['graph']}/refresh_access_token", params={
                    "grant_type": cfg["refresh_grant"], "access_token": acct["token"],
                }))
            except (AccountError, httpx.HTTPError) as e:
                log.warning("Could not renew the %s login: %s", platform, e)
                acct["refreshed_at"] = now  # try again tomorrow, not every few seconds
                acct["refresh_error"] = str(e)
                self.db.set_kv(f"account:{platform}", acct)
                continue
            acct.update(token=data["access_token"], expires_at=now + float(data.get("expires_in", 60 * 86400)),
                        refreshed_at=now, refresh_error=None)
            self.db.set_kv(f"account:{platform}", acct)
            renewed.append(platform)
        return renewed

    def expiring_soon(self, now: float | None = None) -> list[str]:
        """Platforms whose login will lapse within 3 days (renewal has been failing)."""
        now = now or time.time()
        out = []
        for platform in PLATFORMS:
            acct = self.db.get_kv(f"account:{platform}")
            if acct and acct.get("expires_at") and acct["expires_at"] - now < 3 * 86400:
                out.append(platform)
        return out
