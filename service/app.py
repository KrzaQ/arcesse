"""FlareSolverr-compatible API service backed by Camoufox."""

from __future__ import annotations

import base64
import itertools
import logging
import os
import pathlib
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from urllib.parse import urlparse

from camoufox.sync_api import Camoufox
from fastapi import FastAPI
from pydantic import BaseModel

log = logging.getLogger("arcesse-service")
logging.basicConfig(
    level=getattr(logging, os.environ.get("LOG_LEVEL", "info").upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(message)s",
)

app = FastAPI()

# Log lines carry a request number. The URL itself appears only at LOG_LEVEL=debug.
_request_ids = itertools.count(1)

# Camoufox picks a free X display by looking at the lock files in /tmp. Two
# launches at the same time can pick the same display, and then the request that
# finishes first kills the display of the other one.
_launch_lock = threading.Lock()


@contextmanager
def launch_browser() -> Iterator:
    """Start a browser. Only the start is serialized, not the fetch."""
    camoufox = Camoufox(
        headless="virtual",
        humanize=True,
        geoip=True,
        locale="en-US",
        block_webgl=False,
        ff_version=147,
        i_know_what_im_doing=True,
    )
    with _launch_lock:
        browser = camoufox.__enter__()
    try:
        yield browser
    finally:
        camoufox.__exit__(None, None, None)


class RequestBody(BaseModel):
    cmd: str
    url: str = ""
    maxTimeout: int = 60000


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
    log.debug("[%d] URL: %s", request_id, body.url)
    start = time.monotonic()

    try:
        with launch_browser() as browser:
            context = browser.contexts[0] if browser.contexts else browser.new_context()
            page = context.new_page()

            # Navigate to the site origin first so the real request has
            # Referer and Sec-Fetch-Site: same-origin (like a real user).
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

            # Download URLs may interrupt normal navigation, so tolerate
            # errors when a download was successfully captured.
            try:
                page.goto(body.url, timeout=timeout_s * 1000, wait_until="domcontentloaded")
            except Exception as nav_exc:
                if captured_download is None:
                    raise
                log.info("[%d] Navigation interrupted by download, continuing", request_id)

            cookies_raw = context.cookies()
            user_agent = page.evaluate("() => navigator.userAgent")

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
                log.debug("[%d] Filename: %s", request_id, suggested_filename)
            else:
                # Normal page: wait for settle, then grab HTML.
                elapsed = time.monotonic() - start
                remaining_ms = max((timeout_s - elapsed) * 1000, 1000)
                try:
                    page.wait_for_load_state("networkidle", timeout=remaining_ms)
                except Exception:
                    pass
                response_body = page.content()
                final_url = page.url
                is_download = False
                suggested_filename = ""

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
        # Playwright puts the URL in its messages, so the details are debug only.
        log.error("[%d] Failed: %s", request_id, type(exc).__name__)
        log.debug("[%d] Details", request_id, exc_info=True)
        return {"status": "error", "message": str(exc)}
