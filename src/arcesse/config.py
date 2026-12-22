from __future__ import annotations

import os
from pathlib import Path

DEFAULT_BACKEND_URL = "http://localhost:8191"
DEFAULT_TIMEOUT = 60000  # milliseconds

ENV_BACKEND_URL = "ARCESSE_BACKEND_URL"
ENV_TIMEOUT = "ARCESSE_TIMEOUT"
ENV_COOKIES_DIR = "ARCESSE_COOKIES_DIR"


def resolve_backend_url(flag_value: str | None) -> str:
    """Resolve backend URL: CLI flag > env var > default."""
    if flag_value:
        return flag_value
    return os.environ.get(ENV_BACKEND_URL, DEFAULT_BACKEND_URL)


def resolve_cookies_dir(flag_value: str | None) -> Path | None:
    """Resolve cookie directory: CLI flag > env var > none (keep no cookies)."""
    value = flag_value or os.environ.get(ENV_COOKIES_DIR)
    return Path(value).expanduser() if value else None


def resolve_timeout(flag_value: int | None) -> int:
    """Resolve timeout: CLI flag > env var > default."""
    if flag_value is not None:
        return flag_value
    env = os.environ.get(ENV_TIMEOUT)
    if env:
        return int(env)
    return DEFAULT_TIMEOUT
