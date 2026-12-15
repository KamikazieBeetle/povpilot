"""MCP server exposing the posting queue as tools.

Meta AI Connectors (developer preview, early access) let Meta AI call tools a
service defines "through an API or MCP". Once Tyler's account has access, point
a connector at this server and "Hey Meta, post my last clip" can reach it
without WhatsApp in the middle. It also works today with any MCP client.

Run:  povpilot mcp            (stdio)
      povpilot mcp --http     (streamable HTTP on 127.0.0.1:8766/mcp; put it
                               behind your reverse proxy with auth)
"""
from __future__ import annotations

from .pipeline import App


def build_mcp(app: App):
    from mcp.server.mcpserver import MCPServer

    server = MCPServer(
        name="povpilot",
        instructions="Controls Tyler's social posting queue. Drafts are written from captures on his glasses. "
        "Nothing is published until approve_draft is called. Read a draft back to him before approving it.",
    )

    @server.tool()
    def list_pending_drafts() -> list[dict]:
        """List drafts waiting for Tyler's approval, newest first, with caption and any risk flags."""
        return [
            {"id": p["id"], "kind": p["kind"], "summary": p["draft"]["summary"], "caption": p["draft"]["caption"],
             "format": p["draft"]["format"], "risk_flags": p["draft"]["risk_flags"]}
            for p in app.pending()
        ]

    @server.tool()
    def approve_draft(draft_id: int) -> str:
        """Publish a pending draft to Tyler's accounts. Public and hard to undo: only call when he clearly said to post it."""
        return app.approve(draft_id)

    @server.tool()
    def reject_draft(draft_id: int) -> str:
        """Discard a pending draft without posting it."""
        return app.reject(draft_id)

    @server.tool()
    def revise_draft(draft_id: int, instruction: str) -> str:
        """Rewrite a pending draft following Tyler's instruction (for example "shorter" or "drop the hashtags"). Returns the new version to read back to him."""
        return app.revise(draft_id, instruction)

    @server.tool()
    def say(text: str) -> str:
        """Pass along anything Tyler said about his posts in his own words and get a spoken reply."""
        return app.handle_text(text)

    return server
