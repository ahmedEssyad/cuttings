"""sign_in / sign_out: the tool's own signed-in browser for sites that show more to logged-in visitors."""

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.browser import accounts
from cuttings.mcp_server import accounts_browsers, app


def _key(site):
    key = accounts.site_key(site)
    if key is None:
        raise ToolError('Sign-in is for: %s (not %r).' % (accounts.names(), site))
    return key


@app.server.tool(structured_output=False)
def sign_in(site: str) -> str:
    """Sign the tool in to a site that shows more to logged-in visitors (site: 'x' or 'facebook'), so it can
    read posts, threads and timelines there. The first call opens that site's own window in front at its
    login page: the USER signs in there themselves (password, 2FA, any check) with an account made for this
    tool - never a personal one, since automated reading can get an account restricted. Call sign_in again
    once they are done: it confirms and hides the window. The tool never sees or stores the password; the
    session stays in that site's own Chrome profile, on this computer only, for every session. It only
    reads there: it never posts, likes, follows, sends messages or opens Stories, and it paces itself (see
    session_status). sign_out removes the session."""
    key = _key(site)
    name = accounts.SITES[key]['name']
    signed, handle, checkpoint = accounts_browsers.confirm(key)
    if checkpoint:
        accounts_browsers.browser_of(key).show()
        return ('%s shows a security check in its window: ask the user to deal with it there, then call '
                'sign_in("%s") again. Nothing more is sent to %s until then.' % (name, key, name))
    if signed:
        accounts_browsers.finish_sign_in(key, handle)
        who = accounts_browsers.record(key).get('handle')
        return ('Signed in to %s%s. The tool reads %s signed in when a page needs it (the citation screenshot of '
                'a public post is still taken logged out), at most %d requests an hour. Check that this is the '
                'account made for the tool%s. sign_out("%s") removes the session from this computer.'
                % (name, ' as ' + who if who else '', name, accounts_browsers.lane_of(key).per_hour,
                   ' (%s)' % who if who else '', key))
    accounts_browsers.open_sign_in(key)
    return ('The %s window is open in front at its login page. Ask the user to sign in there with an account '
            'made for this tool (not their own: automated reading can get an account restricted). They type the '
            'password and any code themselves; the tool does not see it. When they are done, call sign_in("%s") '
            'again to confirm.' % (name, key))


@app.server.tool(structured_output=False)
def sign_out(site: str) -> str:
    """Remove the tool's session for a site ('x' or 'facebook') from this computer: its window closes and
    its profile (cookies included) is deleted."""
    key = _key(site)
    name = accounts.SITES[key]['name']
    accounts_browsers.sign_out(key)
    return ('Signed out of %s on this computer: its session and profile are deleted. The session may still be '
            'listed on %s\'s side (its settings list where the account is logged in) until it expires or is '
            'logged out there.' % (name, name))
