from pathlib import Path

from povpilot import media
from povpilot.brain import Draft, keyword_command


def drain(app):
    while app.run_once():
        pass


def test_probe_and_frames(samples):
    info = media.probe(samples["video"])
    assert info.kind == "video" and info.has_audio and 5.5 < info.duration < 6.5
    assert (info.width, info.height) == (720, 960)
    frames = media.sample_frames(samples["video"], info)
    assert len(frames) >= 4 and all(f[1][:2] == b"\xff\xd8" for f in frames)
    pinfo = media.probe(samples["photo"])
    assert pinfo.kind == "photo" and pinfo.duration == 0


def test_render_video_trims(samples, tmp_path):
    info = media.probe(samples["video"])
    out = tmp_path / "o.mp4"
    media.render_video(samples["video"], out, info, 1.0, 4.0)
    assert 2.7 < media.probe(out).duration < 3.3


def test_render_photo_pads_wide_images(samples, tmp_path):
    out = tmp_path / "o.jpg"
    media.render_photo(samples["photo"], out)
    info = media.probe(out)
    assert info.width / info.height <= 1.92  # Instagram's widest allowed ratio


def test_full_flow_video(app, samples):
    row, msg = app.ingest(samples["video"])
    assert msg == "Queued."
    assert app.ingest(samples["video"])[1] == "Already have this one."
    drain(app)
    post = app.db.get(row["id"])
    assert post["status"] == "pending" and post["draft"]["format"] == "reel"
    assert "Draft 1." in app.notifier.sent[-1]

    assert app.handle_text("make it shorter") .startswith("Draft 1.")
    assert app.db.get(row["id"])["revisions"] == 1
    assert "Posting draft 1" in app.handle_text("post it")
    drain(app)
    post = app.db.get(row["id"])
    assert post["status"] == "posted" and "instagram" in post["results"]
    call = app.publishers[0].calls[0]
    assert call["media_url"].startswith("https://example.test/media/") and call["kind"] == "video"
    # The public render is removed once Meta has had its chance to fetch it.
    assert not list(app.s.public_dir.iterdir())
    assert "Posted draft 1" in app.notifier.sent[-1]


def test_reject_and_unknown(app, samples):
    app.ingest(samples["photo"])
    drain(app)
    assert "did not catch" in app.handle_text("the weather is nice")
    assert app.handle_text("nah skip that") == "Skipped draft 1."
    assert app.db.get(1)["status"] == "rejected"
    assert app.handle_text("post it") == "Nothing is waiting on you."
    assert not app.publishers[0].calls


def test_never_guesses_between_several(app, samples):
    app.ingest(samples["photo"])
    app.ingest(samples["video"])
    drain(app)
    app._last_pitched = None  # e.g. after a restart
    assert app.handle_text("post it").startswith("Which one?")
    assert "Posting draft 1" in app.handle_text("post number 1")
    assert app.db.get(2)["status"] == "pending"


def test_auto_mode_respects_risk_flags(app, samples):
    app.s.autonomy = "auto"

    class Flagging(type(app.brain)):
        def draft(self, **kw):
            d = super().draft(**kw)
            return d.model_copy(update={"risk_flags": ["a child's face is clearly visible"]})

    app.brain = Flagging()
    app.ingest(samples["photo"])
    drain(app)
    assert app.db.get(1)["status"] == "pending"
    assert "Heads up" in app.notifier.sent[-1]

    app.brain = type(app.brain).__mro__[1]()
    app.ingest(samples["video"])
    drain(app)
    assert app.db.get(2)["status"] == "posted"


def test_not_worth_posting_is_skipped_quietly(app, samples):
    class Picky(type(app.brain)):
        def draft(self, **kw):
            return super().draft(**kw).model_copy(update={"worth_posting": False})

    app.brain = Picky()
    app.ingest(samples["photo"])
    drain(app)
    assert app.db.get(1)["status"] == "skipped" and not app.notifier.sent


def test_watch_dir(app, samples, tmp_path):
    watch = tmp_path / "watch"
    watch.mkdir()
    app.s.watch_dir = watch
    (watch / "a.jpg").write_bytes(samples["photo"].read_bytes())
    assert app.scan_watch_dir() == 0  # first sighting: wait for the size to settle
    assert app.scan_watch_dir() == 1
    assert app.scan_watch_dir() == 0


def test_keyword_commands_are_conservative():
    assert keyword_command("post it").action == "approve"
    assert keyword_command("don't post that").action == "reject"
    assert keyword_command("post it but make it funnier").action == "revise"
    assert keyword_command("what's pending").action == "list"
    assert keyword_command("hello there").action == "unknown"
    assert keyword_command("post number 12").post_id == 12
    assert keyword_command("skip all of them").action == "reject_all"


def test_draft_schema_is_structured_output_friendly():
    schema = Draft.model_json_schema()
    assert set(schema["required"]) == set(schema["properties"])  # every field required
