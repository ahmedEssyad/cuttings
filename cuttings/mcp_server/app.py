"""The MCP server object and how every tool is registered: the project a call is for,
errors that say why, JSON that numpy values cannot break."""

import functools
import inspect
import json
import os
import sys

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.utilities import func_metadata
from mcp_types import CallToolResult

from cuttings.mcp_server import formatting, instructions, state, versions


server = MCPServer("cuttings", instructions=instructions.INSTRUCTIONS)
NO_PROJECT_TOOLS = {'set_project', 'browser', 'health_check', 'job_status', 'cancel_job'}
PROJECT_HELP = ('\nproject: the project folder for this call only (default: the current one, see set_project) - '
                'callers working in parallel pass their own.')


def _with_project(fn):
    """fn with an extra project=None argument that sets the project for the call."""
    signature = inspect.signature(fn, eval_str=True)
    if fn.__name__ in NO_PROJECT_TOOLS or 'project' in signature.parameters:
        return fn

    @functools.wraps(fn)
    def call(*args, project: str | None = None, **kwargs):
        if not project:
            return fn(*args, **kwargs)
        chosen = _project_named(project)
        previous = getattr(state.current_call, 'project', None)
        state.current_call.project = chosen
        try:
            return fn(*args, **kwargs)
        finally:
            state.current_call.project = previous

    parameters = list(signature.parameters.values()) + [
        inspect.Parameter('project', inspect.Parameter.KEYWORD_ONLY, default=None, annotation=str | None)]
    call.__signature__ = signature.replace(parameters=parameters)
    call.__doc__ = (fn.__doc__ or '') + PROJECT_HELP
    del call.__wrapped__   # the schema comes from __signature__
    return call


def json_default(value):
    """numpy numbers and booleans (from frame analysis) as plain ones; sets and tuples as lists."""
    if hasattr(value, 'item') and callable(value.item):
        return value.item()
    if isinstance(value, (set, frozenset, tuple)):
        return list(value)
    raise TypeError('Object of type %s is not JSON serializable' % type(value).__name__)


def _explained(fn):
    """fn whose unexpected errors say what went wrong: the SDK turns any exception that is not a ToolError
    into a bare "Error executing tool X" (a cut_clip failure once showed only that). The
    traceback goes to the server log (stderr)."""
    @functools.wraps(fn)
    def call(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ToolError:
            raise
        except Exception as e:
            import traceback
            traceback.print_exc(file=sys.stderr)
            where = traceback.extract_tb(e.__traceback__)[-1]
            old = versions.stale()
            if old:         # the likeliest cause, and one the caller can end
                raise ToolError('%s failed (%s: %s). Likely cause: %s, then try again.' % (
                    fn.__name__, type(e).__name__, formatting.short(str(e), 200) or '-', old))
            raise ToolError('%s failed with an internal error, not because of what was asked: %s: %s (in %s, line %d; '
                            'the full traceback is in the server log). Trying again will fail the same way; report it.'
                            % (fn.__name__, type(e).__name__, formatting.short(str(e), 200) or '-', os.path.basename(where.filename),
                               where.lineno))
    return call


def data(tool, **fields):
    """Give the reply of the tool being served its data (MCP structured content, next to the text): what a
    page shows as cards, the same facts the text says. tool: the tool's own name - a tool another tool
    calls does not put its data on the outer reply."""
    state.current_call.data = dict(fields, tool=tool)


DATA_TOOLS = {'search_images', 'search_videos', 'search_news', 'results', 'search_history', 'job_status',
              'read_article', 'video_details', 'download', 'more_like_this', 'brand_palette',
              'search_posts', 'account_posts'}
DATA_HELP = ('\ndata: True adds the reply\'s data as fields (MCP structured content) next to its text - for a page '
             'that shows the results as cards. Leave it out when you read the reply yourself: some clients show '
             'only the data when there is any.')


def _with_data(fn):
    """fn with an extra data=False argument, for the tools that can give their reply as data: with
    data=True the reply carries what the tool attached with data(...)."""
    if fn.__name__ not in DATA_TOOLS:
        return fn
    signature = inspect.signature(fn, eval_str=True)

    @functools.wraps(fn)
    def call(*args, data: bool = False, **kwargs):
        state.current_call.data = None
        result = fn(*args, **kwargs)
        attached, state.current_call.data = getattr(state.current_call, 'data', None), None
        if not data or not attached or attached.get('tool') != fn.__name__:
            return result
        return CallToolResult(content=func_metadata._convert_to_content(result),
                              structured_content=json.loads(json.dumps(attached, default=json_default)))

    parameters = list(signature.parameters.values()) + [
        inspect.Parameter('data', inspect.Parameter.KEYWORD_ONLY, default=False, annotation=bool)]
    call.__signature__ = signature.replace(parameters=parameters)
    call.__doc__ = (fn.__doc__ or '') + DATA_HELP
    del call.__wrapped__   # the schema comes from __signature__
    return call


def _project_named(name):
    clean = state.session.images.sanitize_filename(str(name).strip())
    if not clean or not os.path.isdir(os.path.join(state.session.projects, clean)):
        raise ToolError('No project called %r in %s (set_project creates one).' % (name, state.session.projects))
    return clean


_register_tool = server.tool


def _tool(*args, **kwargs):
    register = _register_tool(*args, **kwargs)

    def decorate(fn):
        register(_with_project(_explained(_with_data(fn))))
        return fn   # the module keeps the plain function: tools call each other directly
    return decorate


server.tool = _tool
