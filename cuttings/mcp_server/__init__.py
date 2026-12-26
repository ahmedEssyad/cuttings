"""MCP server: lets Claude search Google Images, Videos, Short videos and News, read and capture pages,
save material into a project folder with its sources, and check a script's facts and footage.

Layout:
    app         the MCP server object and the wrapper every tool is registered through
    state       the session of this process: sessions.Session and its mixins (project, Chrome, Google)
    tools/      the tools, one module per group; importing the package registers them
    saving/     saving pictures and videos into a project
    the rest    services the tools share: links, searches, jobs, transcripts, checks, profiles...

Run it with `cuttings` (stdio transport) or `python -m cuttings.mcp_server`.
"""
