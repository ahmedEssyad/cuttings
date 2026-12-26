"""The MCP tools, one module per group. Importing this package registers every tool."""

from cuttings.mcp_server.tools import (
    accounts, board, browser, check_assets, claims, clip, commons, coverage, cross_check, data_pack, download, footage,
    frames, harvest, headline, health, jobs, manifest, official, pages, palette, picture_search, privacy, profile,
    posts, project, quote, results, search, source_pack, stocks, stories, story, timeline, transcribe)

__all__ = [
    'accounts', 'board', 'browser', 'check_assets', 'claims', 'clip', 'commons', 'coverage', 'cross_check', 'data_pack',
    'download', 'footage', 'frames', 'harvest', 'headline', 'health', 'jobs', 'manifest', 'official',
    'pages', 'palette', 'picture_search', 'posts', 'privacy', 'profile', 'project', 'quote', 'results', 'search', 'source_pack', 'stocks',
    'stories', 'story', 'timeline', 'transcribe']
