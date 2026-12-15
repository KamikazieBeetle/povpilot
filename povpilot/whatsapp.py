"""WhatsApp Cloud API: the channel Tyler's glasses can speak and listen on.

The glasses read incoming WhatsApp messages aloud and let Tyler reply by
voice, so a WhatsApp conversation with this bot is a hands-free control
surface that works today with no custom glasses app.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
from typing import Any, Protocol

import httpx

log = logging.getLogger("povpilot.whatsapp")

GRAPH = "https://graph.facebook.com/v25.0"


class Notifier(Protocol):
    def send(self, text: str) -> None: ...


class LogNotifier:
    """Fallback when WhatsApp is not configured. Messages show in the dashboard log."""

    def __init__(self) -> None:
        self.sent: list[str] = []

    def send(self, text: str) -> None:
        self.sent.append(text)
        log.info("[notify] %s", text)


class WhatsAppNotifier:
    def __init__(self, phone_number_id: str, token: str, owner, template: str = "", template_lang: str = "en_US",
                 client: httpx.Client | None = None):
        """`owner` is a number, or a function returning the currently paired number."""
        self.url = f"{GRAPH}/{phone_number_id}/messages"
        self.token = token
        self._owner = owner if callable(owner) else (lambda: owner)
        self.template, self.template_lang = template, template_lang
        self.http = client or httpx.Client(timeout=30)

    def _post(self, payload: dict[str, Any]) -> httpx.Response:
        return self.http.post(self.url, json={"messaging_product": "whatsapp", "to": self._owner(), **payload},
                              headers={"Authorization": f"Bearer {self.token}"})

    def send(self, text: str) -> None:
        if not self._owner():
            log.info("[notify, no phone paired yet] %s", text)
            return
        resp = self._post({"type": "text", "text": {"body": text[:4000]}})
        if resp.status_code < 400:
            return
        # Free-form messages only go through within 24h of Tyler's last message.
        # Outside that window WhatsApp requires a pre-approved template.
        if self.template:
            resp = self._post({
                "type": "template",
                "template": {
                    "name": self.template,
                    "language": {"code": self.template_lang},
                    "components": [{"type": "body", "parameters": [{"type": "text", "text": text[:900].replace("\n", " ")}]}],
                },
            })
            if resp.status_code < 400:
                return
        log.error("WhatsApp send failed: %s %s", resp.status_code, resp.text[:300])


def verify_signature(app_secret: str, body: bytes, header: str | None) -> bool:
    if not app_secret:
        return False
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


def extract_messages(payload: dict[str, Any]) -> list[tuple[str, str]]:
    """Pull (sender_number, text) pairs out of a webhook delivery."""
    out = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for msg in change.get("value", {}).get("messages", []) or []:
                if msg.get("type") == "text":
                    out.append((msg.get("from", ""), msg["text"].get("body", "")))
    return out


class LiveNotifier:
    """Uses WhatsApp when it is configured (now, not just at startup), else logs."""

    def __init__(self, settings, owner):
        self.s, self.owner, self.log = settings, owner, LogNotifier()

    def send(self, text: str) -> None:
        s = self.s
        if s.wa_phone_number_id and s.wa_access_token:
            WhatsAppNotifier(s.wa_phone_number_id, s.wa_access_token, self.owner, s.wa_template_name, s.wa_template_lang).send(text)
        else:
            self.log.send(text)


def build_notifier(settings, owner) -> Notifier:
    return LiveNotifier(settings, owner)
