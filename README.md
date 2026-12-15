# POV Pilot

Tyler captures on his Meta glasses. Claude Fable 5.2 picks the good ones, trims them, writes the caption in his voice, and reads it to him through the glasses. He says "post it". It goes to Instagram and Threads.

```
glasses ──auto-import──▶ phone photos ──Shortcut / sync──▶ POST /ingest
                                                              │
                                             ffmpeg: frames, transcript
                                                              │
                                        Claude Fable 5.2: worth posting? trim,
                                        caption, alt text, risk flags
                                                              │
                         ┌────────── WhatsApp message, read aloud by the glasses
                         ▼
        "Hey Meta, reply: post it"  /  "make it shorter"  /  "skip it"
                         │
                         ▼
          Instagram Graph API + Threads API (official publishing endpoints)
```

## What is real and what is not (checked December 2026)

| Thing | Status | What it means here |
|---|---|---|
| Glasses auto-import captures to the phone's photo app | Real, on by default | This is how media leaves the glasses. It runs when the glasses are in the case or folded, with Wi-Fi and Bluetooth on. |
| Posting to Instagram and Threads by API | Real | Needs an Instagram professional (creator or business) account. Media must sit at a public URL while Meta fetches it. About 100 API posts per 24 hours. |
| Glasses read WhatsApp messages aloud and take voice replies | Real first-party feature | This is the hands-free approval loop. Confirm on Tyler's pair that messages from a business number are announced. |
| Custom "Hey Meta" commands that talk to your own service | Not available to the public yet | Meta AI Connectors do exactly this, but they are in developer preview with an early access sign-up and cannot be submitted for release. `povpilot mcp` is ready for when access arrives. |
| Wearables Device Access Toolkit 1.0 | Real since 30 Sept 2026 | A native iOS/Android app can now be launched with "Hey Meta" and use the camera, mic and speech recognition. That is a possible phase two (a native companion app). It does not give access to the glasses' existing gallery, and the assistant itself stays first-party. |
| Web apps on the glasses | Display glasses only | Only relevant if Tyler has Meta Ray-Ban Display. |
| A fully automatic API from glasses straight to a server | Does not exist | The phone is always the bridge. |

Sources: Meta's wearables developer FAQ and Connect 2026 recap, Meta's auto-import help page, and the Instagram content publishing docs.

## Deploy

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/KamikazieBeetle/povpilot)

Tyler's step-by-step iPhone guide: [docs/TYLER.md](docs/TYLER.md). Helper's guide: [docs/HOSTING.md](docs/HOSTING.md).

## Who does what

**Tyler** taps the button, signs up for Render with his own card (about $7 a month plus a little for the disk), and waits a few minutes. He opens his new site, taps **Make it mine**, and lands on his setup page ([docs/TYLER.md](docs/TYLER.md)). There he logs in to Instagram and Threads, installs one Shortcut, pairs WhatsApp with one tap, and pastes a few captions so drafts sound like him. There is nothing to fill in on Render.

**Luke** gets a private link from Tyler's setup page and adds the keys on the site's `/keys` page ([docs/HOSTING.md](docs/HOSTING.md)): a Claude API key, and the IDs from one Meta developer app. Tyler never handles a key.

## Try it locally

```bash
pip install -e ".[dev,mcp]"        # needs Python 3.11+ and ffmpeg
cp .env.example .env               # fill in as you go
povpilot check                     # says what is still missing

# Try the plumbing with no accounts and no API key:
povpilot --demo add some_clip.mp4
povpilot --demo work
povpilot --demo say "post it"

# For real:
ant auth login                     # or set ANTHROPIC_API_KEY
povpilot serve                     # dashboard at https://your-host/?key=YOUR_TOKEN
```

`POVPILOT_DRY_RUN=true` is the default, so nothing is posted until you turn it off.

## How Tyler uses it

1. Shoot as normal. Put the glasses in the case at some point.
2. A while later his glasses say: "Draft 12. Sunset from the ridge. Caption: earned this one. Say post it, skip it, or tell me what to change."
3. He says "Hey Meta, reply post it", or "reply make it funnier", or ignores it.

Weak or accidental captures never reach him. Anything with a risk flag (a child's face, someone who looks unaware, readable private details) is announced with a heads up and is never auto-posted.

`POVPILOT_AUTONOMY=auto` skips the question for drafts scoring 8 or higher with no flags. Start in `approve` mode and switch once the captions sound right.

## Layout

| File | Job |
|---|---|
| `povpilot/brain.py` | Claude Fable 5.2 calls: drafting and understanding spoken commands. The prompts live here. |
| `povpilot/pipeline.py` | Ingest, draft, approve, publish. One background worker, state in SQLite. |
| `povpilot/media.py` | ffmpeg: frames for Claude, trimmed H.264 renders, optional Whisper transcript. |
| `povpilot/publishers.py` | Instagram and Threads publishing. |
| `povpilot/whatsapp.py` | WhatsApp Cloud API in and out. |
| `povpilot/accounts.py` | Instagram and Threads login, token storage and automatic renewal. |
| `povpilot/server.py` | Upload endpoint, public media, webhook, dashboard, login callbacks. |
| `povpilot/setup_page.py` | Tyler's setup page at `/setup`. |
| `render.yaml`, `fly.toml`, `Dockerfile` | Deploy files. |
| `povpilot/mcp_server.py` | The same controls as MCP tools, for Meta AI Connectors. |
| `voice.md` | Fallback voice profile, used until Tyler fills in his own on the setup page. |
| `BUILD_PROMPT.md` | The brief used to build this, for rebuilding or extending it with Claude. |

## Claude usage

Model `claude-fable-5-2`, structured outputs into Pydantic models, system prompt cached, refusal fallbacks on (`fallbacks="default"`), effort `medium` for drafts and `low` for commands. No `thinking` or sampling parameters are sent because Fable 5.2 rejects them. A photo costs one call with one image; a video costs one call with up to 8 frames.

## Known limits

- Captured audio is only understood if you install the transcription extra (`pip install ".[transcribe]"`). Without it Claude judges video on frames alone.
- One capture becomes one post. Carousels and multi-clip edits are not built.
- The iPhone Shortcut cannot be shipped as a file from here, because Apple only allows sharing from an Apple device. The setup page gives four manual steps, or an Install button once Luke shares one by iCloud link.
- One server serves one person. Hosting it for several friends would need per-user accounts.
- Keys saved on the `/keys` page are stored unencrypted in the SQLite file on the server's disk.
- A fresh server belongs to whoever opens it first. Claim it as soon as the deploy finishes.
- Tested with fakes for Claude, Instagram, Threads and WhatsApp. Nothing here has been run against the live services yet, including the login exchange with Meta.
