"""The whole workflow: ingest -> draft -> ask Tyler -> publish."""
from __future__ import annotations

import logging
import re
import secrets
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from . import media
from .accounts import Accounts
from .brain import Brain, BrainRefused, Command, Draft
from .config import Settings
from .db import DB
from .publishers import Publisher
from .whatsapp import Notifier

log = logging.getLogger("povpilot")

_claim_lock = threading.Lock()
HELP = "Say post it, skip it, or tell me what to change. Ask what's pending to hear the queue."


class App:
    def __init__(self, settings: Settings, db: DB, brain: Brain, publishers, notifier: Notifier,
                 accounts: Accounts | None = None):
        """`publishers` is a list, or a function returning the list to use right now."""
        self.s, self.db, self.brain, self.publishers, self.notifier = settings, db, brain, publishers, notifier
        self.accounts = accounts or Accounts(settings, db)
        self._last_upkeep = 0.0
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._watch_sig: dict[str, tuple[int, float]] = {}
        self._watch_done: dict[str, tuple[int, float]] = {}
        self._last_pitched: int | None = None

    # ---- Ownership of a fresh deploy -------------------------------------------
    def claimed(self) -> bool:
        return bool(self.s.token)

    def claim(self) -> str:
        """First visitor to a fresh server becomes its owner. Returns the new access token."""
        with _claim_lock:
            if self.claimed():
                raise PermissionError("Already claimed.")
            token = secrets.token_urlsafe(32)
            self.db.set_kv("token", token)
            self.s.token = token
            return token

    def save_keys(self, values: dict) -> None:
        saved = self.db.get_kv("keys") or {}
        saved.update({k: v for k, v in values.items() if v not in (None, "")})
        self.db.set_kv("keys", saved)
        self.s.apply_overrides(saved)
        self._wake.set()

    # ---- Who Tyler is --------------------------------------------------------
    def owner_number(self) -> str:
        """Tyler's WhatsApp number: paired from the setup page, or fixed in the environment."""
        return self.db.get_kv("wa_owner") or self.s.wa_owner_number

    def pair_code(self) -> str:
        code = self.db.get_kv("wa_pair_code")
        if not code:
            code = f"{secrets.randbelow(900000) + 100000}"
            self.db.set_kv("wa_pair_code", code)
            self.db.set_kv("wa_pair_misses", 0)
        return code

    def try_pair(self, sender: str, text: str) -> bool:
        """First message from Tyler's phone carries the code shown on his setup page."""
        if self.owner_number() or not sender:
            return False
        code = self.db.get_kv("wa_pair_code")
        if code and code in re.findall(r"\d{6}", text):
            self.db.set_kv("wa_owner", sender)
            self.db.del_kv("wa_pair_code")
            return True
        misses = (self.db.get_kv("wa_pair_misses") or 0) + 1
        self.db.set_kv("wa_pair_misses", misses)
        if misses >= 10:  # someone is guessing: change the code
            self.db.del_kv("wa_pair_code")
        return False

    def voice_profile(self) -> str:
        saved = self.db.get_kv("voice")
        if saved and (saved.get("about") or saved.get("captions")):
            return (
                f"About {self.s.owner_name}, in his own words:\n{saved.get('about', '').strip() or '(not given)'}\n\n"
                f"Captions he has written that sound right:\n{saved.get('captions', '').strip() or '(none yet)'}"
            )
        return self.s.voice_profile()

    def upkeep(self) -> None:
        """Hourly: renew logins, and warn once a day if one is about to lapse."""
        now = time.time()
        if now - self._last_upkeep < 3600:
            return
        self._last_upkeep = now
        self.accounts.refresh_due(now)
        lapsing = self.accounts.expiring_soon(now)
        if lapsing and now - (self.db.get_kv("lapse_warned") or 0) > 86400:
            self.db.set_kv("lapse_warned", now)
            self.notifier.send(
                f"Your {' and '.join(lapsing)} login is about to expire and I could not renew it. "
                "Open your setup page and connect it again."
            )

    # ---- Ingest -------------------------------------------------------------
    def ingest(self, path: Path, *, move: bool = False) -> tuple[dict[str, Any] | None, str]:
        """Register a media file. Returns (row, message). Safe to call twice with the same file."""
        kind = media.kind_for(path.name)
        if not kind:
            return None, f"Ignored {path.name}: not a photo or video."
        digest = media.sha256_file(path)
        dest = self.s.inbox_dir / f"{digest[:16]}{path.suffix.lower()}"
        if not dest.exists():
            (shutil.move if move else shutil.copy2)(str(path), str(dest))
        elif move and path != dest:
            path.unlink(missing_ok=True)
        row, created = self.db.add(digest, str(dest), kind)
        self._wake.set()
        return row, ("Queued." if created else "Already have this one.")

    def scan_watch_dir(self) -> int:
        """Pick up files dropped in the watch folder once they have stopped growing."""
        if not self.s.watch_dir or not self.s.watch_dir.is_dir():
            return 0
        count = 0
        for f in sorted(self.s.watch_dir.iterdir()):
            if not f.is_file() or f.name.startswith(".") or not media.kind_for(f.name):
                continue
            st = f.stat()
            sig = (st.st_size, st.st_mtime)
            if self._watch_sig.get(f.name) != sig:
                self._watch_sig[f.name] = sig  # new or still being written; check next pass
                continue
            if self._watch_done.get(f.name) == sig:
                continue
            _, msg = self.ingest(f)
            self._watch_done[f.name] = sig
            count += msg == "Queued."
        return count

    # ---- Drafting -----------------------------------------------------------
    def _make_draft(self, post: dict[str, Any], previous: Draft | None = None, instruction: str | None = None) -> Draft:
        src = Path(post["src_path"])
        info = media.probe(src)
        transcript = post["transcript"]
        if transcript is None:
            transcript = media.transcribe(src, info)
        frames = media.sample_frames(src, info)
        if not post["thumb_name"]:
            thumb = f"{secrets.token_urlsafe(16)}.jpg"
            media.thumbnail(src, self.s.thumbs_dir / thumb, info)
            self.db.update(post["id"], thumb_name=thumb)
        self.db.update(post["id"], duration=info.duration, width=info.width, height=info.height, transcript=transcript)
        return self.brain.draft(
            kind=info.kind, duration=info.duration, frames=frames, transcript=transcript,
            voice_profile=self.voice_profile(), recent_captions=self.db.recent_captions(),
            previous=previous, instruction=instruction,
        )

    def draft_next(self) -> bool:
        if not self.brain.ready():
            return False  # no Claude key yet: leave captures queued until one is saved
        post = self.db.claim("new", "drafting")
        if not post:
            return False
        pid = post["id"]
        try:
            draft = self._make_draft(post)
        except BrainRefused as e:
            self.db.update(pid, status="skipped", error=str(e))
            return True
        except Exception as e:  # noqa: BLE001
            log.exception("Drafting post %s failed", pid)
            self.db.update(pid, status="failed", error=f"Drafting failed: {e}")
            return True
        if not draft.worth_posting:
            self.db.update(pid, status="skipped", draft=draft.model_dump())
            log.info("Skipped #%s: %s", pid, draft.summary)
            return True
        auto = (
            self.s.autonomy == "auto"
            and draft.score >= self.s.auto_min_score
            and not draft.risk_flags
        )
        self.db.update(pid, status="approved" if auto else "pending", draft=draft.model_dump())
        if not auto:
            self.notifier.send(self._pitch(pid, draft))
        return True

    def _pitch(self, pid: int, draft: Draft) -> str:
        self._last_pitched = pid
        text = f"Draft {pid}. {draft.spoken_pitch}"
        if draft.risk_flags:
            text += " Heads up: " + "; ".join(draft.risk_flags) + "."
        return text

    # ---- Publishing ---------------------------------------------------------
    def publish_next(self) -> bool:
        post = self.db.claim("approved", "publishing")
        if not post:
            return False
        pid, draft = post["id"], Draft(**post["draft"])
        out: Path | None = None
        try:
            publishers: list[Publisher] = self.publishers() if callable(self.publishers) else self.publishers
            if not publishers:
                raise RuntimeError("No account is connected yet. Open the setup page and connect Instagram.")
            src = Path(post["src_path"])
            info = media.probe(src)
            name = f"{secrets.token_urlsafe(24)}{'.mp4' if info.kind == 'video' else '.jpg'}"
            out = self.s.public_dir / name
            if info.kind == "video":
                media.render_video(src, out, info, draft.trim_start, draft.trim_end)
            else:
                media.render_photo(src, out)
            self.db.update(pid, public_name=name)
            url = f"{self.s.public_base_url}/media/{name}"
            results: dict[str, Any] = {}
            errors: list[str] = []
            for pub in publishers:
                try:
                    results[pub.name] = pub.publish(
                        kind=info.kind, fmt=draft.format, media_url=url, caption=draft.caption,
                        threads_text=draft.threads_text, alt_text=draft.alt_text,
                    )
                except Exception as e:  # noqa: BLE001 - one platform failing should not block the other
                    log.exception("Publishing #%s to %s failed", pid, pub.name)
                    errors.append(f"{pub.name}: {e}")
            if results:
                self.db.update(pid, status="posted", results=results, error="; ".join(errors) or None)
                where = " and ".join(results)
                msg = f"Posted draft {pid} to {where}."
                if errors:
                    msg += " But " + "; ".join(errors)
                self.notifier.send(msg)
            else:
                raise RuntimeError("; ".join(errors))
        except Exception as e:  # noqa: BLE001
            log.exception("Publishing post %s failed", pid)
            self.db.update(pid, status="failed", error=f"Publishing failed: {e}")
            self.notifier.send(f"Draft {pid} did not post. {e}")
        finally:
            # The rendered file only needs to be public while Meta fetches it.
            if out is not None:
                out.unlink(missing_ok=True)
        return True

    # ---- Commands (voice, chat, dashboard, MCP all land here) ----------------
    def pending(self) -> list[dict[str, Any]]:
        return self.db.list("pending")

    def approve(self, pid: int) -> str:
        post = self.db.get(pid)
        if not post or post["status"] != "pending":
            return f"Draft {pid} is not waiting for approval."
        self.db.update(pid, status="approved")
        self._wake.set()
        return f"Posting draft {pid} now."

    def reject(self, pid: int) -> str:
        post = self.db.get(pid)
        if not post or post["status"] != "pending":
            return f"Draft {pid} is not waiting for approval."
        self.db.update(pid, status="rejected")
        return f"Skipped draft {pid}."

    def revise(self, pid: int, instruction: str) -> str:
        post = self.db.get(pid)
        if not post or post["status"] != "pending":
            return f"Draft {pid} is not waiting for approval."
        try:
            new = self._make_draft(post, previous=Draft(**post["draft"]), instruction=instruction)
        except Exception as e:  # noqa: BLE001
            log.exception("Revising post %s failed", pid)
            return f"I could not rewrite draft {pid}: {e}"
        self.db.update(pid, draft=new.model_dump(), revisions=post["revisions"] + 1)
        return self._pitch(pid, new)

    def describe_queue(self) -> str:
        items = self.pending()
        if not items:
            return "Nothing is waiting on you."
        lines = [f"{len(items)} waiting."] + [f"Draft {p['id']}: {p['draft']['summary']}" for p in items[:5]]
        return " ".join(lines)

    def handle_text(self, text: str) -> str:
        """Entry point for anything Tyler says or types."""
        text = text.strip()
        if not text:
            return HELP
        items = self.pending()
        cmd: Command = self.brain.interpret(text, items)
        if cmd.action == "list":
            return self.describe_queue()
        if cmd.action == "unknown":
            return "I did not catch that. " + HELP
        if not items:
            return "Nothing is waiting on you."
        if cmd.action == "approve_all":
            return " ".join(self.approve(p["id"]) for p in items)
        if cmd.action == "reject_all":
            return " ".join(self.reject(p["id"]) for p in items)
        ids = {p["id"] for p in items}
        pid = cmd.post_id if cmd.post_id in ids else None
        if pid is None:
            if cmd.post_id is not None:
                return f"There is no draft {cmd.post_id} waiting. " + self.describe_queue()
            if self._last_pitched in ids:
                pid = self._last_pitched  # "post it" means the one he just heard
            elif len(items) == 1:
                pid = items[0]["id"]
            else:
                # Never guess which one to make public.
                return "Which one? " + self.describe_queue()
        if cmd.action == "approve":
            return self.approve(pid)
        if cmd.action == "reject":
            return self.reject(pid)
        return self.revise(pid, cmd.instruction or text)

    # ---- Worker -------------------------------------------------------------
    def run_once(self) -> bool:
        """Do one unit of work. Returns True if anything happened."""
        self.upkeep()
        did = bool(self.scan_watch_dir())
        did |= self.draft_next()
        did |= self.publish_next()
        return did

    def _loop(self) -> None:
        self.db.requeue_stuck()
        while not self._stop.is_set():
            try:
                busy = self.run_once()
            except Exception:  # noqa: BLE001
                log.exception("Worker pass failed")
                busy = False
            if not busy:
                self._wake.wait(timeout=5.0)
                self._wake.clear()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="povpilot-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=10)


def build_app(settings: Settings | None = None, *, demo: bool = False) -> App:
    from .brain import ClaudeBrain, DemoBrain
    from .publishers import build_publishers
    from .whatsapp import build_notifier

    settings = settings or Settings.from_env()
    settings.ensure_dirs()
    db = DB(settings.db_path)
    # A one-click deploy starts with an empty environment: the token comes from
    # the claim page and the keys from the keys page, both stored on the disk.
    if not settings.token:
        settings.token = db.get_kv("token") or ""
    settings.apply_overrides(db.get_kv("keys") or {})
    if not settings.wa_verify_token:
        if not db.get_kv("wa_verify_token"):
            db.set_kv("wa_verify_token", secrets.token_urlsafe(16))
        settings.wa_verify_token = db.get_kv("wa_verify_token")
    brain: Brain = DemoBrain() if demo else ClaudeBrain(settings.model, settings.effort, api_key=lambda: settings.anthropic_api_key)
    accounts = Accounts(settings, db)
    notifier = build_notifier(settings, lambda: db.get_kv("wa_owner") or settings.wa_owner_number)
    return App(settings, db, brain, lambda: build_publishers(settings, accounts), notifier, accounts)
