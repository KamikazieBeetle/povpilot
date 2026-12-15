# Helper's guide (for Luke)

Tyler owns and pays for the server. You do the technical part once, in a browser, without touching his hosting account.

## 1. Tyler deploys (5 minutes, his part)

1. He taps the **Deploy to Render** button in the README and creates a Render account with his own card. The blueprint needs the Starter plan plus a small disk, roughly $7 to $10 a month. Check Render's current pricing.
2. He taps **Deploy Blueprint**. There is nothing to fill in.
3. When it says Live he opens the site address, for example `https://povpilot-xxxx.onrender.com`, and taps **Make it mine**. A new server belongs to whoever does this first, so he should do it straight away.
4. His setup page shows a private link under **One thing first**. He sends it to you. That link is the key to his server, so use a private message.

If the repository is private, Render can only deploy it for someone whose GitHub account can see it. Either make the repository public (it contains no secrets) or add Tyler as a collaborator.

## 2. You add the keys (about 45 minutes, your part)

Open the link Tyler sent. It lands on the **Keys** page of his server. The top of that page lists the four values you will paste into Meta's dashboard.

**Claude.** Paste an Anthropic API key from console.anthropic.com. Usage is billed to whoever owns the key, so decide with Tyler whose it is. Fable 5.2 needs an organisation with standard 30 day data retention.

**One Meta developer app**, created at developers.facebook.com under your account:

1. Add the **Instagram** product, choose **API setup with Instagram login**. Copy the **Instagram app ID** and **Instagram app secret** to the Keys page. These differ from the main app ID at the top of the dashboard.
2. Add the Instagram redirect URL shown on the Keys page.
3. App roles: add Tyler's Instagram account as an **Instagram tester**. He accepts under Instagram Settings, Website permissions (or Apps and websites), Tester invites. While the app stays in development mode only testers can connect, and it should not need App Review.
4. Optional, Threads: add the **Threads** product, copy its app ID and secret, add the Threads redirect URL, add Tyler as a Threads tester.
5. **WhatsApp**: add the product. Use the test number to try it and register a real number before relying on it. Copy the phone number ID, a permanent system user access token (the default token expires in a day), the main app secret, and the bot's phone number to the Keys page. In the webhook settings paste the webhook URL and verify token from the Keys page and subscribe to **messages**.
6. Recommended: create a utility message template with one variable, for example `New draft ready: {{1}}`, and enter its name. WhatsApp only allows free-form messages within 24 hours of Tyler's last message, and the template covers the gaps.

Press Save. Tyler's setup page now shows working **Connect Instagram** and **Open WhatsApp and pair** buttons. Tokens last about 60 days; the server renews them and messages Tyler if a renewal ever fails.

## 3. Optional: a one-tap Shortcut

Apple only lets Shortcuts be shared from an Apple device, so there is no ready-made file. If you have an iPhone, build the shortcut once using the steps on the setup page, add an import question for the upload link, share it as an iCloud link, and paste that link on the Keys page. Tyler then gets an **Install the Shortcut** button. Without it he follows four short steps.

## 4. Go live

The server starts in practice mode: everything works except the final post. Watch a few drafts with Tyler on his queue page, then tick **Post for real** on the Keys page.

Later, if he trusts the captions, tick the second box to post strong drafts with no risk flags without asking.

## Things to know

- Keys entered on the Keys page are stored unencrypted on the server's disk. Anyone with Tyler's private link can replace them, though the page never shows saved secrets back.
- You can also set everything as environment variables instead (see `.env.example`), or deploy to Fly.io (`fly.toml`) or any Docker host.
- Meta AI Connectors (true "Hey Meta, post it" with no WhatsApp) are still early access. When you get in, run `povpilot mcp --http` and register it as a connector.
- For speech in videos to be understood, add `pip install ".[transcribe]"` to the Dockerfile and use an instance with at least 2 GB of memory.
- Everything lives in `/data`. Back up the disk if history matters.
