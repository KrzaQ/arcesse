from __future__ import annotations

import json

from arcesse.backends.base import Cookie

CLEARANCE_COOKIE = "cf_clearance"


def to_netscape_jar(cookies: list[Cookie], user_agent: str = "") -> str:
    """Format cookies as a Netscape cookie jar file (compatible with curl -b).

    Cloudflare accepts the cookies only with the User-Agent that got them, so
    the jar carries it in a comment.
    """
    lines = [
        "# Netscape HTTP Cookie File",
        "# https://curl.se/docs/http-cookies.html",
    ]
    if user_agent:
        lines.append(f"# User-Agent: {user_agent}")
    lines.append("")
    for c in cookies:
        prefix = "#HttpOnly_" if c.http_only else ""
        tailmatch = "TRUE" if c.domain.startswith(".") else "FALSE"
        secure = "TRUE" if c.secure else "FALSE"
        # The browser reports -1 for a session cookie. curl drops such a line.
        expires = str(max(int(c.expires), 0))
        lines.append(
            f"{prefix}{c.domain}\t{tailmatch}\t{c.path}\t{secure}\t{expires}\t{c.name}\t{c.value}"
        )
    return "\n".join(lines) + "\n"


def to_json(cookies: list[Cookie]) -> str:
    """Format cookies as a JSON array."""
    return json.dumps(
        [
            {
                "name": c.name,
                "value": c.value,
                "domain": c.domain,
                "path": c.path,
                "expires": c.expires,
                "secure": c.secure,
                "httpOnly": c.http_only,
            }
            for c in cookies
        ],
        indent=2,
    )
