"""Checks the request we send to Claude without calling the API."""
from types import SimpleNamespace

from povpilot.brain import ClaudeBrain, Command, Draft


class FakeMessages:
    def __init__(self, output):
        self.output, self.calls = output, []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(stop_reason="end_turn", parsed_output=self.output)


def make(output):
    fake = FakeMessages(output)
    client = SimpleNamespace(beta=SimpleNamespace(messages=fake))
    return ClaudeBrain(client=client), fake


DRAFT = Draft(worth_posting=True, score=9, summary="s", format="reel", caption="c", threads_text="t", alt_text="a",
              trim_start=None, trim_end=None, risk_flags=[], spoken_pitch="p")


def test_draft_request_shape():
    brain, fake = make(DRAFT)
    out = brain.draft(kind="video", duration=6.0, frames=[(1.0, b"\xff\xd8a"), (3.0, b"\xff\xd8b")], transcript="[0.0-1.0] yo",
                      voice_profile="VOICE-MARKER", recent_captions=["old one"])
    assert out is DRAFT
    call = fake.calls[0]
    assert call["model"] == "claude-fable-5-2"
    assert "thinking" not in call and "temperature" not in call  # Fable 5.2 rejects both
    assert call["fallbacks"] == "default" and call["betas"] == ["server-side-fallback-2026-07-01"]
    assert call["output_format"] is Draft and call["output_config"] == {"effort": "medium"}
    assert "VOICE-MARKER" in call["system"][0]["text"] and call["system"][0]["cache_control"] == {"type": "ephemeral"}
    content = call["messages"][0]["content"]
    assert sum(b["type"] == "image" for b in content) == 2
    assert any("Frame at 3.0s" in b.get("text", "") for b in content)
    assert any("old one" in b.get("text", "") for b in content)


def test_interpret_uses_low_effort_and_lists_pending():
    brain, fake = make(Command(action="approve", post_id=None, instruction=""))
    cmd = brain.interpret("yeah send it", [{"id": 4, "draft": {"summary": "sunset", "caption": "wow"}}])
    assert cmd.action == "approve"
    assert fake.calls[0]["output_config"] == {"effort": "low"}
    assert "#4: sunset" in fake.calls[0]["messages"][0]["content"][0]["text"]


def test_interpret_falls_back_to_keywords_when_api_fails():
    brain, fake = make(None)
    fake.parse = lambda **kw: (_ for _ in ()).throw(RuntimeError("down"))
    assert brain.interpret("skip it", []).action == "reject"
