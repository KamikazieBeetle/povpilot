from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="povpilot", description="Zero-effort posting for Meta AI glasses.")
    parser.add_argument("--demo", action="store_true", help="Run without Claude (canned drafts). For trying the plumbing.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    serve = sub.add_parser("serve", help="Run the server and background worker.")
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, default=8765)

    add = sub.add_parser("add", help="Queue local photos or videos.")
    add.add_argument("files", nargs="+", type=Path)

    sub.add_parser("work", help="Process the queue once and exit.")
    sub.add_parser("list", help="Show the queue.")
    say = sub.add_parser("say", help='Send a command as Tyler would say it, e.g. povpilot say "post it".')
    say.add_argument("text", nargs="+")
    sub.add_parser("check", help="Check configuration and say what is missing.")
    sub.add_parser("link", help="Print the setup link to send to Tyler.")

    mcp = sub.add_parser("mcp", help="Run the MCP server (for Meta AI Connectors or any MCP client).")
    mcp.add_argument("--http", action="store_true")
    mcp.add_argument("--port", type=int, default=8766)

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s", stream=sys.stderr)

    from .config import Settings
    from .pipeline import build_app

    settings = Settings.from_env()

    if args.cmd == "check":
        return _check(settings)
    if args.cmd == "link":
        build_app(settings, demo=True)  # loads a token created by the claim page
        if not (settings.token and settings.public_base_url):
            print("Set POVPILOT_TOKEN and POVPILOT_PUBLIC_BASE_URL first.", file=sys.stderr)
            return 2
        print(f"{settings.public_base_url}/setup?key={settings.token}")
        return 0

    app = build_app(settings, demo=args.demo)

    if args.cmd == "serve":
        import uvicorn

        from .server import create_server

        if not settings.token:
            print("No owner yet: the first person to open the home page claims this server.", file=sys.stderr)
        uvicorn.run(create_server(app), host=args.host, port=args.port, log_level="info")
    elif args.cmd == "add":
        for f in args.files:
            row, msg = app.ingest(f)
            print(f"{f.name}: {msg}" + (f" (#{row['id']})" if row else ""))
    elif args.cmd == "work":
        app.db.requeue_stuck()
        while app.run_once():
            pass
        print(app.describe_queue())
    elif args.cmd == "list":
        for p in app.db.list():
            d = p["draft"] or {}
            print(f"#{p['id']:<4} {p['status']:<10} {p['kind']:<5} {d.get('caption', '')[:70]!r}" + (f"  ! {p['error']}" if p["error"] else ""))
    elif args.cmd == "say":
        print(app.handle_text(" ".join(args.text)))
        while app.publish_next():
            pass
    elif args.cmd == "mcp":
        from .mcp_server import build_mcp

        server = build_mcp(app)
        app.start()
        if args.http:
            import uvicorn

            uvicorn.run(server.streamable_http_app(), host="127.0.0.1", port=args.port)
        else:
            server.run()
    return 0


def _check(s) -> int:
    import os
    import shutil

    def line(ok: bool, label: str, hint: str = "") -> bool:
        print(("  ok   " if ok else "  MISS ") + label + ("" if ok or not hint else f"  ->  {hint}"))
        return ok

    print("Core")
    good = line(bool(shutil.which("ffmpeg") and shutil.which("ffprobe")), "ffmpeg installed", "install ffmpeg")
    good &= line(bool(s.token), "POVPILOT_TOKEN set", "pick a long random string")
    good &= line(s.public_base_url.startswith("https://"), "POVPILOT_PUBLIC_BASE_URL is https", "Meta must be able to download media from it")
    have_key = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN") or (Path.home() / ".config/anthropic").exists())
    good &= line(have_key, "Claude credentials found", "run `ant auth login` or set ANTHROPIC_API_KEY")
    print(f"  info model={s.model} effort={s.effort} autonomy={s.autonomy} dry_run={s.dry_run}")
    print("Login buttons on the setup page")
    line(bool(s.ig_app_id and s.ig_app_secret), "Instagram login", "set IG_APP_ID and IG_APP_SECRET")
    line(bool(s.threads_app_id and s.threads_app_secret), "Threads login (optional)", "set THREADS_APP_ID and THREADS_APP_SECRET")
    if s.public_base_url:
        print(f"  info add these redirect URLs in the Meta app: {s.public_base_url}/oauth/instagram/callback and {s.public_base_url}/oauth/threads/callback")
    print("Voice channel")
    line(bool(s.wa_phone_number_id and s.wa_access_token and s.wa_app_secret), "WhatsApp sending and webhook", "set WA_PHONE_NUMBER_ID, WA_ACCESS_TOKEN, WA_APP_SECRET")
    line(bool(s.wa_business_number), "WhatsApp pairing button", "set WA_BUSINESS_NUMBER to the bot's number")
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
