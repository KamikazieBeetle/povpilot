"""The editor. Claude Fable 5.2 watches each clip and writes the post.

Two jobs:
  1. draft():      frames + transcript + Tyler's voice profile -> Draft
  2. interpret():  whatever Tyler said or typed -> Command

Both return validated Pydantic objects through structured outputs.
"""
from __future__ import annotations

import base64
import logging
import re
from typing import Literal, Protocol

from pydantic import BaseModel, Field

log = logging.getLogger("povpilot.brain")

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class Draft(BaseModel):
    worth_posting: bool = Field(description="False for accidental captures, blurry or boring clips, or anything Tyler would not want public.")
    score: int = Field(description="1 to 10. How strong this is as a post for Tyler's audience. 8+ means clearly worth posting.")
    summary: str = Field(description="One plain sentence saying what is in the clip, so Tyler recognises it without seeing it.")
    format: Literal["reel", "photo", "story"] = Field(description="reel for video worth keeping on the grid, photo for stills, story for casual moments that are fun today but not grid-worthy.")
    caption: str = Field(description="Instagram caption in Tyler's voice, hashtags included if any. Empty string for stories.")
    threads_text: str = Field(description="Text for the Threads version. Conversational, no hashtags, under 400 characters.")
    alt_text: str = Field(description="Accessibility description of the image. Used for photos.")
    trim_start: float | None = Field(description="Video only: second where the good part starts, or null to keep the start.")
    trim_end: float | None = Field(description="Video only: second where the good part ends, or null to keep the end.")
    risk_flags: list[str] = Field(description="Reasons a human should look before this goes public. Empty when there are none.")
    spoken_pitch: str = Field(description="What gets read aloud into Tyler's glasses to ask for approval. Under 40 words, no hashtags, no emoji, natural speech. Say what the clip is and read the caption.")


class Command(BaseModel):
    action: Literal["approve", "approve_all", "reject", "reject_all", "revise", "list", "unknown"]
    post_id: int | None = Field(description="Which pending draft this is about. Null means the most recent one Tyler was told about.")
    instruction: str = Field(description="For revise: what to change, in Tyler's words. Otherwise empty.")


class BrainRefused(RuntimeError):
    pass


class Brain(Protocol):
    def draft(self, *, kind: str, duration: float, frames: list[tuple[float, bytes]], transcript: str | None,
              voice_profile: str, recent_captions: list[str], previous: Draft | None = None,
              instruction: str | None = None) -> Draft: ...

    def interpret(self, text: str, pending: list[dict]) -> Command: ...


EDITOR_SYSTEM = """\
You are the social media editor for one person, Tyler. Tyler wears Meta AI glasses and \
captures photos and short videos from his own point of view all day. He is charismatic and \
good on camera, and he does not want to spend any time on posting. Your job is to look at \
each capture and turn the good ones into posts he would be proud of, so that his only \
involvement is saying "post it".

How the footage works: it is first person, shot from his eye line. He is usually behind the \
camera, so you hear him more than you see him. Clips are often started by voice or a button \
press, so the first and last second or two may be dead air or a hand moving to the frame. \
Many captures are accidental or throwaway. A real editor would pass on most of them, and \
so should you. Passing on a weak clip is a good outcome, because every draft you send costs \
Tyler attention.

What makes a clip worth posting: a clear moment (something funny, beautiful, impressive, \
surprising or warm), something Tyler says that lands, a view people would want to see \
through his eyes. What does not: nothing happening, heavy blur, a pocket recording, a clip \
that only makes sense if you were there.

Before anything goes public, think about who else is in it. Flag in risk_flags, in plain \
words, anything a careful friend would want Tyler to see first: identifiable children, \
someone who looks unaware or unhappy to be filmed, private settings (bathrooms, medical, \
someone's home they did not invite cameras into), screens or papers with readable personal \
details, licence plates or addresses, anyone in a bad moment, and anything Tyler says that \
he might regret. Flags do not stop a draft. They make sure a human looks.

Writing the caption: you are writing as Tyler, in first person, and it must sound like him \
and not like a brand. His voice profile is below, and where it includes captions he has \
written, treat those as the truest guide. Describe only what is really in the frames and \
transcript. If you cannot tell where he is or who he is with, do not guess. When he says \
something good in the clip, let the caption play off it instead of repeating it.

Trimming: for video, pick the stretch that holds attention, starting right where the moment \
begins. Use the frame timestamps and transcript times. Leave both trims null when the whole \
clip works.

The spoken_pitch is read aloud through the glasses' speakers while Tyler is doing something \
else, so write it for the ear: say which clip it is, read him the caption, and stop.

<voice_profile>
{voice_profile}
</voice_profile>
"""

COMMAND_SYSTEM = """\
Tyler controls his posting queue by voice through his glasses, or by typing. His message has \
usually been through speech to text, so expect mishearings and no punctuation. Work out what \
he wants done with his pending drafts.

- approve: he wants it posted ("post it", "yeah send it", "looks good", "ship it").
- reject: he does not want it ("nah", "skip that", "delete it").
- revise: he wants it changed before posting. Put what he asked for in instruction. If he \
says to post it with a change ("post it but make it shorter"), that is revise, because he \
should hear the new version first.
- approve_all / reject_all: only when he clearly means every pending draft.
- list: he is asking what is waiting.
- unknown: anything else, or when acting on a guess could post something he did not mean to.

Posting is public and hard to take back, so when you are unsure between approve and anything \
else, choose unknown. Set post_id only when he names a number that matches a pending draft.
"""


def _image_block(jpeg: bytes) -> dict:
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.standard_b64encode(jpeg).decode()},
    }


class ClaudeBrain:
    """Real implementation on the Anthropic API."""

    def __init__(self, model: str = "claude-fable-5-2", effort: str = "medium", client=None, api_key=None):
        """`api_key` may be a function, so a key saved on the keys page is picked up without a restart."""
        self._fixed_client = client
        self._api_key = api_key if callable(api_key) else (lambda: api_key)
        self._client = None
        self._client_key: str | None = None
        self.model = model
        self.effort = effort

    def ready(self) -> bool:
        import os
        from pathlib import Path

        return bool(
            self._fixed_client or self._api_key() or os.environ.get("ANTHROPIC_API_KEY")
            or os.environ.get("ANTHROPIC_AUTH_TOKEN") or (Path.home() / ".config/anthropic").exists()
        )

    @property
    def client(self):
        if self._fixed_client is not None:
            return self._fixed_client
        key = self._api_key() or None
        if self._client is None or key != self._client_key:
            import anthropic

            # With no key given, the zero-arg client uses ANTHROPIC_API_KEY or an `ant auth login` profile.
            self._client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
            self._client_key = key
        return self._client

    def _parse(self, *, system: str, content, schema, effort: str):
        response = self.client.beta.messages.parse(
            model=self.model,
            max_tokens=16000,
            betas=[FALLBACK_BETA],
            # If Fable's safety classifiers decline a request, the API reruns it
            # on a fallback model inside the same call.
            fallbacks="default",
            # Thinking is always on for Fable 5.2; effort is the only depth control.
            output_config={"effort": effort},
            # The system prompt (rules + voice profile) is identical on every
            # call, so cache it.
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": content}],
            output_format=schema,
        )
        if response.stop_reason == "refusal":
            raise BrainRefused("Claude declined to process this clip.")
        if response.stop_reason == "max_tokens" or response.parsed_output is None:
            raise RuntimeError(f"Claude returned no usable output (stop_reason={response.stop_reason}).")
        return response.parsed_output

    def draft(self, *, kind, duration, frames, transcript, voice_profile, recent_captions,
              previous=None, instruction=None) -> Draft:
        content: list[dict] = []
        if kind == "video":
            content.append({"type": "text", "text": f"New capture: a {duration:.1f} second video. Frames sampled through it:"})
            for t, jpeg in frames:
                content.append({"type": "text", "text": f"Frame at {t:.1f}s"})
                content.append(_image_block(jpeg))
            content.append({
                "type": "text",
                "text": "Transcript of the audio, with times:\n" + transcript if transcript
                else "No transcript is available for this clip, so judge it on the visuals.",
            })
        else:
            content.append({"type": "text", "text": "New capture: a photo."})
            content.append(_image_block(frames[0][1]))
        if recent_captions:
            content.append({
                "type": "text",
                "text": "His most recent posted captions, so this one does not repeat them:\n"
                + "\n".join(f"- {c}" for c in recent_captions),
            })
        if previous and instruction:
            content.append({
                "type": "text",
                "text": "You already drafted this:\n" + previous.model_dump_json(indent=2)
                + f"\n\nTyler heard it and said: \"{instruction}\"\n"
                "Redo the draft with his change. Keep everything he did not ask to change.",
            })
        return self._parse(
            system=EDITOR_SYSTEM.format(voice_profile=voice_profile),
            content=content, schema=Draft, effort=self.effort,
        )

    def interpret(self, text: str, pending: list[dict]) -> Command:
        if pending:
            listing = "\n".join(f"- #{p['id']}: {p['draft']['summary']} Caption: {p['draft']['caption']}" for p in pending)
        else:
            listing = "(nothing is pending)"
        content = [{"type": "text", "text": f"Pending drafts, newest first:\n{listing}\n\nTyler's message:\n{text}"}]
        try:
            return self._parse(system=COMMAND_SYSTEM, content=content, schema=Command, effort="low")
        except Exception:  # noqa: BLE001 - a voice command should still work if the API is down
            log.exception("Command interpretation failed; using keyword rules")
            return keyword_command(text)


# --- Offline fallbacks ------------------------------------------------------

_APPROVE = re.compile(r"\b(post it|post that|post|send it|ship it|approve|yes|yeah|yep|looks good|do it|go ahead)\b")
_REJECT = re.compile(r"\b(no|nah|nope|skip|reject|delete|trash|don'?t post|do not post)\b")
_LIST = re.compile(r"\b(what'?s|what is|list|show|pending|queue|anything|status)\b")
_REVISE = re.compile(r"\b(but|change|make it|shorter|longer|funnier|rewrite|redo|instead|remove|add|try)\b")


def keyword_command(text: str) -> Command:
    """Rule-based reading of a command. Conservative: prefers unknown over a wrong approve."""
    t = text.lower().strip()
    m = re.search(r"#?\b(\d{1,6})\b", t)
    post_id = int(m.group(1)) if m else None
    every = bool(re.search(r"\b(all|everything|every one)\b", t))
    if _REVISE.search(t):
        return Command(action="revise", post_id=post_id, instruction=text.strip())
    if _REJECT.search(t):
        return Command(action="reject_all" if every else "reject", post_id=post_id, instruction="")
    if _APPROVE.search(t):
        return Command(action="approve_all" if every else "approve", post_id=post_id, instruction="")
    if _LIST.search(t):
        return Command(action="list", post_id=None, instruction="")
    return Command(action="unknown", post_id=None, instruction="")


class DemoBrain:
    """No API calls. Lets you run the whole pipeline end to end without a key."""

    def ready(self) -> bool:
        return True

    def draft(self, *, kind, duration, frames, transcript, voice_profile, recent_captions,
              previous=None, instruction=None) -> Draft:
        caption = "demo caption from POV Pilot"
        if previous and instruction:
            caption = f"{previous.caption} (revised: {instruction})"
        return Draft(
            worth_posting=True, score=8,
            summary=f"A {kind} captured on the glasses" + (f", {duration:.0f} seconds long." if kind == "video" else "."),
            format="reel" if kind == "video" else "photo",
            caption=caption, threads_text=caption, alt_text="Photo taken from a first person point of view.",
            trim_start=None, trim_end=None, risk_flags=[],
            spoken_pitch=f"New {kind} ready. Caption: {caption}. Say post it, skip it, or tell me what to change.",
        )

    def interpret(self, text: str, pending: list[dict]) -> Command:
        return keyword_command(text)
