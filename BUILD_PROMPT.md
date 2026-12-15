# Build prompt: zero-effort posting from Meta glasses

Paste everything below the line into Claude Code (or any coding agent) running Claude Fable 5.2, in an empty repository. It is written to stand alone.

---

I'd like you to build a tool for my friend Tyler. He just got a pair of Meta AI glasses. He is charismatic, funny, and good on or behind a camera, and the footage he captures through the glasses is the kind of thing people would watch. What he will not do is sit down afterwards, pick clips, trim them, write captions and post. So good footage dies on his phone. The tool exists to close that gap: after he captures something, the only thing he should ever have to do is say yes.

The ideal is that he drives the whole thing by talking to the assistant in his glasses. Treat that as the goal to get as close to as Meta's platform really allows, and be honest in the README about where the platform stops you.

## What I know about the platform, and what you should check

This is my understanding as of December 2026. Meta's glasses platform is moving fast, so search the current docs before relying on any of it, and tell me where reality differs.

- The glasses auto-import photos and videos to the phone's photo library through the Meta AI app, when the glasses are in their case or folded. There is no API from the glasses or the Meta AI app to a server, so the phone has to be the bridge.
- Instagram and Threads both have official publishing APIs. Instagram needs a professional account, takes media from a public URL through a create-container, wait, publish flow, and has a daily post limit. Use these official APIs only. No browser automation and no private endpoints, because losing Tyler's account would be far worse than not having the tool.
- The glasses read incoming WhatsApp messages aloud and let the wearer reply by voice. The WhatsApp Cloud API lets a service hold that conversation. Together these give a hands-free approval loop that works today with no custom glasses software.
- Meta AI Connectors (your API or MCP server as tools the glasses' assistant can call) were announced at Connect 2026 but are in developer preview and cannot be released publicly. This is the eventual right answer for "just talk to the assistant", so make it cheap to adopt later.
- The Wearables Device Access Toolkit reached 1.0 and lets a native phone app be launched by "Hey Meta" and use the camera, mic and speech recognition. That is a bigger project and a possible second phase. It does not expose the glasses' existing gallery, and third parties cannot extend the assistant itself.

## Who runs what

Tyler will own and pay for the hosting himself, and I will help with the technical setup from my own browser. He is not technical and should never see an API key, a token, a config file or a terminal. So there are two people to design for:

- Tyler, the owner. He taps a deploy button, signs up with a cloud host under his own name and card, and confirms. That has to be a true one-click deploy: a Render blueprint (with Fly.io and plain Docker as alternatives) that asks him for nothing, with a persistent disk, and the server working out its own public address. Because the deploy starts with no secrets at all, a fresh server should show a claim page, and the first person to tap it becomes the owner and gets a private access link. After that, everything he has to do happens on a single phone-friendly setup page that shows what is done and what is left.
- Me, the helper. Tyler sends me his private link. I need a keys page on his server where I can enter the Claude API key and the Meta app credentials, switch between practice mode and live, and see the exact redirect and webhook values to paste into Meta's dashboard. Saved keys must take effect without a restart, and saved secrets must never be shown back. Captures that arrive before the Claude key is in should wait in the queue, not fail. Environment variables should still work for people who prefer them.

## What to build

A small service: one process in Docker, state in SQLite on a disk, no other infrastructure. Python is my preference. One server serves one person.

The flow is: a capture arrives from the phone, the service looks at it, Claude decides whether it is worth posting and writes the post, Tyler is asked by voice, and on his yes it is published.

Some things I care about in each stage:

**Tyler's setup page.** Where he lands after claiming his server. Until the keys are in, it should tell him to send me his private link. It should let him:

- Connect Instagram, and optionally Threads, by logging in on Meta's own pages (OAuth). Exchange for long-lived tokens, store them, and renew them in the background before they expire. If renewal keeps failing, tell him by message while there is still time to reconnect. Protect the callback with a single-use state value, since the browser comes back from another site.
- Install the iPhone Shortcut. Give him one upload link to paste, carrying an upload-only key that cannot open his queue or setup page. Apple only allows Shortcuts to be shared from an Apple device, so support an optional iCloud link that I can set to turn this into an Install button, and otherwise show a few short manual steps. Show how many captures have arrived so he can see it working.
- Pair WhatsApp with one tap: a link that opens the chat with a short pairing code already typed. The first phone to send the code becomes the only phone that can control the queue. Rotate the code if someone guesses at it.
- Describe himself and paste captions he has written, which become his voice profile.

**Getting media in.** An authenticated upload endpoint that an iOS Shortcut can POST to, plus a watched folder for people who sync files instead. The phone will resend things, so uploads must be idempotent by content hash.

**Understanding the clip.** Use ffmpeg to sample frames across a video and send them to Claude with timestamps, along with a transcript when speech-to-text is installed (make that optional so the base install stays light).

**The editor.** This is the heart of the tool and it should run on Claude Fable 5.2 (`claude-fable-5-2`) through the official Anthropic SDK. For each capture I want one structured result: whether it is worth posting at all, a score, the format (reel, photo, story), an Instagram caption, a Threads version, alt text, trim points for video, a short pitch written to be heard and not read, and a list of anything a human should look at before it goes public.

Two things matter more than the rest here. First, most glasses captures are accidental or dull, and every draft that reaches Tyler costs him attention, so the editor should pass on weak material without bothering him. Second, the captions have to sound like Tyler and not like a brand account. Take his voice from what he enters on the setup page (with a plain file as the fallback), and have Claude treat the real captions he pastes as the best guide. Feed recent posted captions back in so he does not repeat himself.

Glasses film other people who did not ask to be filmed. Have the editor flag things like identifiable children, people who look unaware or unhappy about the camera, private settings, and readable personal details. A flag should never silently block a post, but a flagged draft must always go to a human, whatever the autonomy setting.

**Asking Tyler.** Send the pitch over WhatsApp so the glasses speak it. His replies come back as dictated text, which will be messy, so have Claude interpret them into approve, reject, revise, or list, against the current pending drafts. Posting is public and hard to undo, so when the meaning is unclear the right move is to ask again and never to guess toward posting. "Post it but make it shorter" should produce a new draft for him to hear, not a post. Only his paired phone number may control the queue, and webhook signatures must be verified.

Also give him a simple phone-friendly queue page with the same controls, so the tool is usable before WhatsApp is set up, and expose the same controls as an MCP server so that Meta AI Connectors can plug in later.

**Publishing.** Render to what the platforms accept, serve the file at an unguessable public URL only while Meta is fetching it, publish to each configured platform independently so one failing does not block the other, and tell Tyler the result. Never automatically retry a publish that was interrupted partway, since it may have gone out.

**Autonomy.** Default to asking about every post. Offer an opt-in mode that posts without asking when the score is high and there are no flags. Ship with a dry-run switch that is on by default so nothing reaches a real account until I turn it off.

## Notes on using Claude well

Fable 5.2 always thinks and rejects `thinking`, `budget_tokens`, sampling parameters, prefill and forced tool choice, so control depth with `output_config.effort` and get structured results through structured outputs (`messages.parse` with a Pydantic model). Enable the server-side refusal fallback and handle a `refusal` stop reason. The system prompt with the voice profile is the same on every call, so cache it. Captioning is routine work, so start at medium effort for drafts and low for command interpretation, and make both configurable. Read the current Anthropic docs or the `claude-api` skill before writing the calls, since this API surface changes.

Write the editor's system prompt the way you would brief a talented human editor on their first day: who Tyler is, how glasses footage behaves, what makes a clip worth posting, and why each rule exists. Avoid lists of shouted rules.

## What done looks like

- I can run the whole pipeline locally with no accounts and no API key, using a demo mode with a canned editor and a dry-run publisher.
- A test suite covers the pipeline end to end with fakes for Claude, Instagram, Threads and WhatsApp, including the cases that protect Tyler: unclear commands do not post, strangers cannot approve, flagged drafts are never auto-posted, duplicate uploads are ignored. Verify the exact request sent to Claude without calling the API.
- Tests also cover the one-click flows: a fresh server can be claimed exactly once, strangers are locked out afterwards, the owner survives a restart, and keys saved in the browser configure everything. And the account flows: the login round trip with a mocked Meta, a forged or reused state being refused, tokens renewing before expiry, pairing, and the upload key being unable to browse.
- A `check` command tells me which credentials are still missing.
- Deploy files for the one-click route and a deploy button in the README.
- A README with an honest table of what Meta supports today versus what is not available, a helper's guide for me (what Tyler does, the Meta developer app, WhatsApp, going live), and a one-page note for Tyler.
- Tell me plainly what you could not verify against live services.

Keep it small. One capture becomes one post and one server serves one person for now. Multi-user hosting, carousels, multi-clip edits, scheduling, analytics and a native glasses app are all reasonable later ideas, so note them and leave them out.
