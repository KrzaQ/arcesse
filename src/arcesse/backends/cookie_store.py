from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

from arcesse.backends.base import Backend, Cookie, Solution
from arcesse.cookies import from_netscape_jar, to_netscape_jar


class CookieStoreBackend:
    """Wraps a backend and keeps the cookies of each host in a directory.

    Each host has one Netscape file, which curl can read too. The file also
    holds the User-Agent, because Cloudflare ties the cookies to it.
    """

    def __init__(self, backend: Backend, directory: Path) -> None:
        self._backend = backend
        self._directory = directory
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)

    def _path(self, url: str) -> Path | None:
        host = urlparse(url).hostname
        return self._directory / f"{host}.txt" if host else None

    def _load(self, url: str) -> tuple[list[Cookie], str]:
        path = self._path(url)
        if path is None or not path.exists():
            return [], ""
        cookies, user_agent = from_netscape_jar(path.read_text())
        now = time.time()
        return [c for c in cookies if c.expires <= 0 or c.expires > now], user_agent

    def _save(self, url: str, solution: Solution) -> None:
        path = self._path(url)
        if path is None:
            return
        # mkstemp makes the file readable only by its owner. The rename keeps a
        # parallel arcesse from reading a half-written file.
        fd, tmp = tempfile.mkstemp(dir=self._directory, prefix=".tmp-")
        try:
            with os.fdopen(fd, "w") as f:
                f.write(to_netscape_jar(solution.cookies, solution.user_agent))
            os.replace(tmp, path)
        except BaseException:
            os.unlink(tmp)
            raise

    def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        session: str | None = None,
        timeout: int = 60000,
        cookies: list[Cookie] | None = None,
        user_agent: str = "",
    ) -> Solution:
        if cookies is None:
            cookies, user_agent = self._load(url)
        solution = self._backend.get(
            url,
            headers=headers,
            session=session,
            timeout=timeout,
            cookies=cookies,
            user_agent=user_agent,
        )
        self._save(url, solution)
        return solution

    def post(
        self,
        url: str,
        *,
        data: str | None = None,
        headers: dict[str, str] | None = None,
        session: str | None = None,
        timeout: int = 60000,
        cookies: list[Cookie] | None = None,
        user_agent: str = "",
    ) -> Solution:
        if cookies is None:
            cookies, user_agent = self._load(url)
        solution = self._backend.post(
            url,
            data=data,
            headers=headers,
            session=session,
            timeout=timeout,
            cookies=cookies,
            user_agent=user_agent,
        )
        self._save(url, solution)
        return solution

    def create_session(self, session_id: str | None = None) -> str:
        return self._backend.create_session(session_id)

    def destroy_session(self, session_id: str) -> None:
        self._backend.destroy_session(session_id)

    def list_sessions(self) -> list[str]:
        return self._backend.list_sessions()
