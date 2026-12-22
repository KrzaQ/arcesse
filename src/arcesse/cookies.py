from __future__ import annotations

import json

from arcesse.backends.base import Cookie

CLEARANCE_COOKIE = "cf_clearance"
USER_AGENT_COMMENT = "# User-Agent: "
HTTP_ONLY_PREFIX = "#HttpOnly_"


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
        lines.append(f"{USER_AGENT_COMMENT}{user_agent}")
    lines.append("")
    for c in cookies:
        prefix = HTTP_ONLY_PREFIX if c.http_only else ""
        tailmatch = "TRUE" if c.domain.startswith(".") else "FALSE"
        secure = "TRUE" if c.secure else "FALSE"
        # The browser reports -1 for a session cookie. curl drops such a line.
        expires = str(max(int(c.expires), 0))
        lines.append(
            f"{prefix}{c.domain}\t{tailmatch}\t{c.path}\t{secure}\t{expires}\t{c.name}\t{c.value}"
        )
    return "\n".join(lines) + "\n"


def from_netscape_jar(text: str) -> tuple[list[Cookie], str]:
    """Read back the cookies and the User-Agent from to_netscape_jar()."""
    cookies: list[Cookie] = []
    user_agent = ""
    for line in text.splitlines():
        if line.startswith(USER_AGENT_COMMENT):
            user_agent = line.removeprefix(USER_AGENT_COMMENT)
            continue
        http_only = line.startswith(HTTP_ONLY_PREFIX)
        line = line.removeprefix(HTTP_ONLY_PREFIX)
        fields = line.split("\t")
        if line.startswith("#") or len(fields) != 7:
            continue
        domain, _, path, secure, expires, name, value = fields
        cookies.append(
            Cookie(
                name=name,
                value=value,
                domain=domain,
                path=path,
                expires=float(expires),
                secure=secure == "TRUE",
                http_only=http_only,
            )
        )
    return cookies, user_agent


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
