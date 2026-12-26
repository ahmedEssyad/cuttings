"""Cuttings: search Google Images, Videos, Short videos and News, capture pages and posts, and an MCP
server that gathers and checks material for videos.

Packages:
    search       Google's search tabs: images (the original tool), videos, news
    browser      Chrome profiles, the egress guard, the shared Google browser and lane
    capture      page captures, cookie banners, blocked pages, headlines, posts
    media        transcripts, framing, faces and text, overlays, quality, credits
    research     claims, evidence in pictures, story tools, facts, Wikidata, stocks
    mcp_server   the MCP server (cuttings)
"""
try:
    from importlib.metadata import version as _package_version
    __version__ = _package_version("cuttings")
except Exception:  # not installed as a package
    __version__ = "dev"


def main():
    """python -m cuttings: the MCP server."""
    from cuttings.mcp_server.main import main as run
    run()
