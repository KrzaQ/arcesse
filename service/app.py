"""FlareSolverr-compatible API service backed by Camoufox."""

from __future__ import annotations

import base64
import itertools
import logging
import os
import pathlib
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from urllib.parse import urlparse

from browserforge.fingerprints import Fingerprint
from camoufox.fingerprints import from_browserforge, generate_fingerprint
from camoufox.sync_api import Camoufox
from fastapi import FastAPI
from pydantic import BaseModel

log = logging.getLogger("arcesse-service")
logging.basicConfig(
    level=getattr(logging, os.environ.get("LOG_LEVEL", "info").upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(message)s",
)

app = FastAPI()

# Log lines carry a request number. The URL itself appears only when the request
# sets `debug` or the service runs with LOG_LEVEL=debug.
_request_ids = itertools.count(1)

# Camoufox picks a free X display by looking at the lock files in /tmp. Two
# launches at the same time can pick the same display, and then the request that
# finishes first kills the display of the other one.
_launch_lock = threading.Lock()

# Cloudflare sets a cookie a few seconds after it shows a challenge. Some sites
# then let the next navigation through, although the challenge page itself never
# clears. So open the URL again while the challenge is stuck.
CHALLENGE_RETRY_S = 10

# A browser that has one of these already passed Cloudflare on this site.
CLOUDFLARE_COOKIES = {"cf_clearance", "__cf_bm"}

FF_VERSION = 147


class ChallengeError(Exception):
    """The Cloudflare challenge did not clear in time."""


def fingerprint_for(user_agent: str) -> Fingerprint | None:
    """Find a random fingerprint that has the given User-Agent."""
    if "Windows" in user_agent:
        target_os = "windows"
    elif "Macintosh" in user_agent:
        target_os = "macos"
    else:
        target_os = "linux"
    # Linux has more than one User-Agent, so one attempt is not enough.
    for _ in range(50):
        fingerprint = generate_fingerprint(os=target_os)
        config = from_browserforge(fingerprint, str(FF_VERSION))
        if config["navigator.userAgent"] == user_agent:
            return fingerprint
    return None


@contextmanager
def launch_browser(fingerprint: Fingerprint | None = None) -> Iterator:
    """Start a browser. Only the start is serialized, not the fetch."""
    camoufox = Camoufox(
        headless="virtual",
        humanize=True,
        geoip=True,
        locale="en-US",
        block_webgl=False,
        ff_version=FF_VERSION,
        fingerprint=fingerprint,
        i_know_what_im_doing=True,
    )
    with _launch_lock:
        browser = camoufox.__enter__()
    try:
        yield browser
    finally:
        camoufox.__exit__(None, None, None)


class ChallengeWatcher:
    """Tracks whether the page on screen is a Cloudflare challenge.

    Cloudflare marks every challenge response with `cf-mitigated: challenge`.
    """

    def __init__(self, page, log_detail: Callable[..., None]) -> None:
        self._page = page
        self._log_detail = log_detail
        self._last_response_challenged = False
        self.active = False
        page.on("response", self._on_response)
        page.on("framenavigated", self._on_navigated)

    def _on_response(self, response) -> None:
        if not response.request.is_navigation_request():
            return
        if response.frame != self._page.main_frame:
            return
        self._last_response_challenged = (
            response.headers.get("cf-mitigated", "").lower() == "challenge"
        )
        self._log_detail(
            "Response %d%s: %s",
            response.status,
            " (challenge)" if self._last_response_challenged else "",
            response.url,
        )

    def _on_navigated(self, frame) -> None:
        # The old document stays on screen until the navigation commits, so the
        # response alone does not mean that the challenge is gone.
        if frame == self._page.main_frame:
            self.active = self._last_response_challenged


class RequestCookie(BaseModel):
    name: str
    value: str
    domain: str = ""
    path: str = "/"
    expiry: float = 0
    secure: bool = False
    httpOnly: bool = False

    def for_browser(self, url: str) -> dict:
        cookie = {
            "name": self.name,
            "value": self.value,
            "expires": self.expiry if self.expiry > 0 else -1,
            "secure": self.secure,
            "httpOnly": self.httpOnly,
        }
        if self.domain:
            return {**cookie, "domain": self.domain, "path": self.path}
        return {**cookie, "url": url}


class RequestBody(BaseModel):
    cmd: str
    url: str = ""
    maxTimeout: int = 60000
    debug: bool = False
    cookies: list[RequestCookie] = []
    userAgent: str = ""


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/v1")
def handle_v1(body: RequestBody) -> dict:
    if body.cmd != "request.get":
        return {"status": "error", "message": f"Unsupported command: {body.cmd}"}

    if not body.url:
        return {"status": "error", "message": "Missing url"}

    timeout_s = body.maxTimeout / 1000
    request_id = next(_request_ids)
    log.info("[%d] Fetching (timeout=%ss)", request_id, timeout_s)

    def log_detail(msg: str, *args, **kwargs) -> None:
        level = logging.INFO if body.debug else logging.DEBUG
        log.log(level, f"[%d] {msg}", request_id, *args, **kwargs)

    log_detail("URL: %s", body.url)
    start = time.monotonic()

    try:
        cookies_in = body.cookies
        fingerprint = None
        if cookies_in and body.userAgent:
            fingerprint = fingerprint_for(body.userAgent)
            if fingerprint is None:
                # Cloudflare would reject the cookies with another User-Agent.
                log.warning("[%d] Unknown User-Agent, ignoring the cookies", request_id)
                cookies_in = []

        with launch_browser(fingerprint) as browser:
            context = browser.contexts[0] if browser.contexts else browser.new_context()
            if cookies_in:
                log.info("[%d] Using %d cookies from the client", request_id, len(cookies_in))
                context.add_cookies([c.for_browser(body.url) for c in cookies_in])
            page = context.new_page()
            challenge = ChallengeWatcher(page, log_detail)

            # Navigate to the site origin first so the real request has
            # Referer and Sec-Fetch-Site: same-origin (like a real user).
            # Cloudflare cookies from an earlier visit make this step useless.
            if not CLOUDFLARE_COOKIES.intersection(c.name for c in cookies_in):
                parsed = urlparse(body.url)
                origin = f"{parsed.scheme}://{parsed.netloc}/"
                page.goto(origin, timeout=timeout_s * 1000, wait_until="domcontentloaded")

            # Listen for downloads only on the real navigation (not the
            # origin warm-up) so we don't accidentally capture the wrong one.
            captured_download = None

            def on_download(dl):
                nonlocal captured_download
                captured_download = dl

            page.on("download", on_download)

            def remaining_s() -> float:
                return timeout_s - (time.monotonic() - start)

            def open_url() -> None:
                # Download URLs may interrupt normal navigation, so tolerate
                # errors when a download was successfully captured.
                try:
                    page.goto(
                        body.url,
                        timeout=max(remaining_s(), 1) * 1000,
                        wait_until="domcontentloaded",
                    )
                except Exception:
                    if captured_download is None:
                        raise
                    log.info("[%d] Navigation interrupted by download, continuing", request_id)

            open_url()

            # The challenge page reloads itself into the real page (or into a
            # download) once the browser passes.
            if challenge.active:
                log.info("[%d] Cloudflare challenge, waiting for it to clear", request_id)
            last_open = time.monotonic()
            while challenge.active and captured_download is None:
                if remaining_s() <= 0:
                    raise ChallengeError(
                        f"Cloudflare challenge did not clear within {timeout_s:g}s"
                    )
                if (
                    time.monotonic() - last_open > CHALLENGE_RETRY_S
                    and remaining_s() > CHALLENGE_RETRY_S / 2
                ):
                    log.info("[%d] Still challenged, opening the URL again", request_id)
                    open_url()
                    last_open = time.monotonic()
                page.wait_for_timeout(250)

            if captured_download is not None:
                # File download path: read bytes before context closes.
                dl_path = captured_download.path()  # blocks until complete
                suggested_filename = captured_download.suggested_filename
                dl_bytes = pathlib.Path(dl_path).read_bytes()
                response_body = base64.b64encode(dl_bytes).decode("ascii")
                final_url = captured_download.url
                is_download = True
                log.info(
                    "[%d] Download captured (%d bytes)", request_id, len(dl_bytes)
                )
                log_detail("Filename: %s", suggested_filename)
            else:
                # Normal page: wait for settle, then grab HTML.
                remaining_ms = max(remaining_s(), 1) * 1000
                try:
                    page.wait_for_load_state("networkidle", timeout=remaining_ms)
                except Exception:
                    pass
                response_body = page.content()
                final_url = page.url
                is_download = False
                suggested_filename = ""

            # Read these last, so that they include the cf_clearance cookie.
            cookies_raw = context.cookies()
            user_agent = page.evaluate("() => navigator.userAgent")

            page.close()

        cookies = [
            {
                "name": c["name"],
                "value": c["value"],
                "domain": c.get("domain", ""),
                "path": c.get("path", "/"),
                "expiry": c.get("expires", 0),
                "secure": c.get("secure", False),
                "httpOnly": c.get("httpOnly", False),
            }
            for c in cookies_raw
        ]

        elapsed = time.monotonic() - start
        log.info("[%d] Fetched in %.1fs", request_id, elapsed)
        log_detail("Final URL: %s (%d characters)", final_url, len(response_body))

        return {
            "status": "ok",
            "message": "",
            "solution": {
                "url": final_url,
                "status": 200,
                "response": response_body,
                "cookies": cookies,
                "userAgent": user_agent,
                "headers": {},
                "isDownload": is_download,
                "filename": suggested_filename,
            },
            "startTimestamp": int(start * 1000),
            "endTimestamp": int(time.monotonic() * 1000),
        }
    except Exception as exc:
        # Playwright puts the URL in its messages, so they count as details.
        log.error("[%d] Failed: %s", request_id, type(exc).__name__)
        log_detail("Details", exc_info=True)
        return {"status": "error", "message": str(exc)}
