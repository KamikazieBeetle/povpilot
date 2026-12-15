"""Publishing to Instagram and Threads through Meta's official APIs.

Both use the same two-step shape: create a media container that points at a
public URL, wait for Meta to fetch and process it, then publish the container.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Protocol

import httpx

log = logging.getLogger("povpilot.publish")


class PublishError(RuntimeError):
    pass


class Publisher(Protocol):
    name: str

    def publish(self, *, kind: str, fmt: str, media_url: str, caption: str, threads_text: str, alt_text: str) -> dict[str, Any]: ...


def _check(resp: httpx.Response) -> dict[str, Any]:
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code >= 400 or "error" in data:
        err = data.get("error", {})
        raise PublishError(err.get("error_user_msg") or err.get("message") or f"HTTP {resp.status_code}: {resp.text[:300]}")
    return data


class _ContainerAPI:
    """Shared create -> poll -> publish flow."""

    name = ""
    status_field = ""
    extra_status_fields = ""
    poll_interval = 5.0
    poll_timeout = 300.0

    def __init__(self, base: str, user_id: str, token: str, client: httpx.Client | None = None):
        self.base, self.user_id, self.token = base.rstrip("/"), user_id, token
        self.http = client or httpx.Client(timeout=60)

    def _post(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        return _check(self.http.post(f"{self.base}/{path}", data={**params, "access_token": self.token}))

    def _get(self, path: str, fields: str) -> dict[str, Any]:
        return _check(self.http.get(f"{self.base}/{path}", params={"fields": fields, "access_token": self.token}))

    def _wait(self, container_id: str) -> None:
        deadline = time.monotonic() + self.poll_timeout
        while True:
            data = self._get(container_id, self.status_field + self.extra_status_fields)
            status = data.get(self.status_field)
            if status == "FINISHED":
                return
            if status in ("ERROR", "EXPIRED"):
                raise PublishError(f"{self.name} could not process the media: {data.get('error_message') or status}")
            if time.monotonic() > deadline:
                raise PublishError(f"{self.name} was still processing the media after {int(self.poll_timeout)}s")
            time.sleep(self.poll_interval)


class InstagramPublisher(_ContainerAPI):
    """Instagram API with Instagram Login. Needs a professional account and the
    instagram_business_basic + instagram_business_content_publish permissions."""

    name = "instagram"
    status_field = "status_code"

    def __init__(self, host: str, version: str, user_id: str, token: str, client: httpx.Client | None = None):
        super().__init__(f"{host}/{version}", user_id, token, client)

    def publish(self, *, kind, fmt, media_url, caption, threads_text, alt_text) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if fmt == "story":
            params["media_type"] = "STORIES"
            params["video_url" if kind == "video" else "image_url"] = media_url
        elif kind == "video":
            params.update(media_type="REELS", video_url=media_url, caption=caption, share_to_feed="true")
        else:
            params.update(image_url=media_url, caption=caption)
            if alt_text:
                params["alt_text"] = alt_text
        container = self._post(f"{self.user_id}/media", params)["id"]
        if kind == "video":
            self._wait(container)
        media_id = self._post(f"{self.user_id}/media_publish", {"creation_id": container})["id"]
        result = {"id": media_id}
        try:
            result["permalink"] = self._get(media_id, "permalink").get("permalink")
        except PublishError:
            log.warning("Posted to Instagram but could not read the permalink")
        return result


class ThreadsPublisher(_ContainerAPI):
    """Threads API. Needs threads_basic + threads_content_publish."""

    name = "threads"
    status_field = "status"
    extra_status_fields = ",error_message"

    def __init__(self, user_id: str, token: str, client: httpx.Client | None = None):
        super().__init__("https://graph.threads.net/v1.0", user_id, token, client)

    def publish(self, *, kind, fmt, media_url, caption, threads_text, alt_text) -> dict[str, Any]:
        params: dict[str, Any] = {"text": threads_text or caption}
        if kind == "video":
            params.update(media_type="VIDEO", video_url=media_url)
        else:
            params.update(media_type="IMAGE", image_url=media_url)
            if alt_text:
                params["alt_text"] = alt_text
        container = self._post(f"{self.user_id}/threads", params)["id"]
        self._wait(container)
        media_id = self._post(f"{self.user_id}/threads_publish", {"creation_id": container})["id"]
        result = {"id": media_id}
        try:
            result["permalink"] = self._get(media_id, "permalink").get("permalink")
        except PublishError:
            log.warning("Posted to Threads but could not read the permalink")
        return result


class DryRunPublisher:
    """Logs instead of posting. Used when POVPILOT_DRY_RUN=true."""

    def __init__(self, name: str = "dry-run"):
        self.name = name
        self.calls: list[dict[str, Any]] = []

    def publish(self, **kwargs) -> dict[str, Any]:
        self.calls.append(kwargs)
        log.info("[dry run] would post to %s: %s", self.name, kwargs)
        return {"id": f"dry-{len(self.calls)}", "permalink": None, "dry_run": True}


_dry = DryRunPublisher("instagram (dry run)")


def build_publishers(settings, accounts) -> list[Publisher]:
    """Built fresh for each publish, so a newly connected or renewed login is used at once."""
    if settings.dry_run:
        return [_dry]
    out: list[Publisher] = []
    if ig := accounts.get("instagram"):
        out.append(InstagramPublisher(settings.ig_api_host, settings.ig_api_version, ig["user_id"], ig["token"]))
    if th := accounts.get("threads"):
        out.append(ThreadsPublisher(th["user_id"], th["token"]))
    return out
