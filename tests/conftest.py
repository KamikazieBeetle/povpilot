import subprocess
from pathlib import Path

import pytest

from povpilot.brain import DemoBrain
from povpilot.config import Settings
from povpilot.db import DB
from povpilot.pipeline import App
from povpilot.publishers import DryRunPublisher
from povpilot.whatsapp import LogNotifier


@pytest.fixture(scope="session")
def samples(tmp_path_factory) -> dict[str, Path]:
    d = tmp_path_factory.mktemp("samples")
    video, photo = d / "clip.mp4", d / "shot.jpg"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=6:size=720x960:rate=30",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=6", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-shortest", str(video)], check=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=3024x1000", "-frames:v", "1", str(photo)],
        check=True)
    return {"video": video, "photo": photo}


@pytest.fixture
def app(tmp_path) -> App:
    s = Settings(data_dir=tmp_path / "data", public_base_url="https://example.test", token="secret-token",
                 dry_run=True, voice_file=tmp_path / "voice.md", wa_app_secret="appsecret",
                 wa_verify_token="verify", wa_owner_number="15550001111")
    s.ensure_dirs()
    return App(s, DB(s.db_path), DemoBrain(), [DryRunPublisher("instagram")], LogNotifier())
