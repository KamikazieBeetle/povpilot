from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


# Settings that can be entered on the keys page after a one-click deploy,
# so nothing has to be typed into the hosting dashboard.
KEY_FIELDS = (
    "anthropic_api_key", "ig_app_id", "ig_app_secret", "threads_app_id", "threads_app_secret",
    "wa_phone_number_id", "wa_access_token", "wa_app_secret", "wa_business_number", "wa_template_name",
    "shortcut_url", "owner_name", "dry_run", "autonomy",
)
SECRET_FIELDS = ("anthropic_api_key", "ig_app_secret", "threads_app_secret", "wa_access_token", "wa_app_secret")


def _public_url() -> str:
    """Explicit setting first, then what the host platform tells us."""
    url = _env("POVPILOT_PUBLIC_BASE_URL") or _env("RENDER_EXTERNAL_URL")
    if not url and _env("RAILWAY_PUBLIC_DOMAIN"):
        url = "https://" + _env("RAILWAY_PUBLIC_DOMAIN")
    if not url and _env("FLY_APP_NAME"):
        url = f"https://{_env('FLY_APP_NAME')}.fly.dev"
    return url.rstrip("/")


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path("./data"))
    public_base_url: str = ""
    token: str = ""
    autonomy: str = "approve"
    auto_min_score: int = 8
    dry_run: bool = True
    watch_dir: Path | None = None
    voice_file: Path = field(default_factory=lambda: Path("./voice.md"))

    model: str = "claude-fable-5-2"
    effort: str = "medium"
    anthropic_api_key: str = ""

    ig_user_id: str = ""
    ig_access_token: str = ""
    ig_api_host: str = "https://graph.instagram.com"
    ig_api_version: str = "v25.0"

    threads_user_id: str = ""
    threads_access_token: str = ""

    wa_phone_number_id: str = ""
    wa_access_token: str = ""
    wa_app_secret: str = ""
    wa_verify_token: str = ""
    wa_owner_number: str = ""
    wa_template_name: str = ""
    wa_template_lang: str = "en_US"
    wa_business_number: str = ""

    # Meta app credentials for the "Connect Instagram / Threads" login buttons.
    ig_app_id: str = ""
    ig_app_secret: str = ""
    threads_app_id: str = ""
    threads_app_secret: str = ""
    # iCloud link to a ready-made Shortcut, shown as an Install button on the setup page.
    shortcut_url: str = ""
    owner_name: str = "Tyler"

    @classmethod
    def from_env(cls) -> "Settings":
        _load_dotenv()
        watch = _env("POVPILOT_WATCH_DIR")
        return cls(
            data_dir=Path(_env("POVPILOT_DATA_DIR", "./data")),
            public_base_url=_public_url(),
            token=_env("POVPILOT_TOKEN"),
            autonomy=_env("POVPILOT_AUTONOMY", "approve").lower(),
            auto_min_score=int(_env("POVPILOT_AUTO_MIN_SCORE", "8")),
            dry_run=_env("POVPILOT_DRY_RUN", "true").lower() in ("1", "true", "yes"),
            watch_dir=Path(watch) if watch else None,
            voice_file=Path(_env("POVPILOT_VOICE_FILE", "./voice.md")),
            model=_env("POVPILOT_MODEL", "claude-fable-5-2"),
            effort=_env("POVPILOT_EFFORT", "medium"),
            anthropic_api_key=_env("ANTHROPIC_API_KEY"),
            ig_user_id=_env("IG_USER_ID"),
            ig_access_token=_env("IG_ACCESS_TOKEN"),
            ig_api_host=_env("IG_API_HOST", "https://graph.instagram.com").rstrip("/"),
            ig_api_version=_env("IG_API_VERSION", "v25.0"),
            threads_user_id=_env("THREADS_USER_ID"),
            threads_access_token=_env("THREADS_ACCESS_TOKEN"),
            wa_phone_number_id=_env("WA_PHONE_NUMBER_ID"),
            wa_access_token=_env("WA_ACCESS_TOKEN"),
            wa_app_secret=_env("WA_APP_SECRET"),
            wa_verify_token=_env("WA_VERIFY_TOKEN"),
            wa_owner_number="".join(c for c in _env("WA_OWNER_NUMBER") if c.isdigit()),
            wa_template_name=_env("WA_TEMPLATE_NAME"),
            wa_template_lang=_env("WA_TEMPLATE_LANG", "en_US"),
            wa_business_number="".join(c for c in _env("WA_BUSINESS_NUMBER") if c.isdigit()),
            ig_app_id=_env("IG_APP_ID"),
            ig_app_secret=_env("IG_APP_SECRET"),
            threads_app_id=_env("THREADS_APP_ID"),
            threads_app_secret=_env("THREADS_APP_SECRET"),
            shortcut_url=_env("POVPILOT_SHORTCUT_URL"),
            owner_name=_env("POVPILOT_OWNER_NAME", "Tyler"),
        )

    def apply_overrides(self, values: dict) -> None:
        """Layer values saved on the keys page over the environment."""
        for key, value in values.items():
            if key in KEY_FIELDS and value not in (None, ""):
                if key == "dry_run":
                    value = value if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes", "on")
                elif key in ("wa_business_number",):
                    value = "".join(c for c in str(value) if c.isdigit())
                setattr(self, key, value)

    @property
    def upload_token(self) -> str:
        """Upload-only secret for the phone Shortcut. Cannot open the dashboard."""
        import hashlib
        import hmac

        return hmac.new(self.token.encode(), b"povpilot-upload", hashlib.sha256).hexdigest()[:32] if self.token else ""

    # Derived paths -------------------------------------------------------
    @property
    def inbox_dir(self) -> Path:
        return self.data_dir / "inbox"

    @property
    def public_dir(self) -> Path:
        return self.data_dir / "public"

    @property
    def thumbs_dir(self) -> Path:
        return self.data_dir / "thumbs"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "povpilot.db"

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.inbox_dir, self.public_dir, self.thumbs_dir):
            d.mkdir(parents=True, exist_ok=True)

    def voice_profile(self) -> str:
        if self.voice_file.exists():
            return self.voice_file.read_text()
        return "No voice profile yet. Write short, natural, first-person captions."
