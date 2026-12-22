# arcesse

Fetch websites behind Cloudflare protection. A lightweight Python CLI that talks to a dockerized browser backend to solve Cloudflare challenges and return clean HTML or cookies.

## Quick Start

```bash
# Start the backend
docker compose up -d

# Install the CLI
make install  # or: uv tool install --force -e .

# Fetch a page (raw HTML)
arcesse fetch https://protected-site.com

# Read a page (clean text/markdown)
arcesse read https://protected-site.com

# Get cookies, then reuse with curl
arcesse cookies https://protected-site.com > cookies.txt
ua=$(sed -n 's/^# User-Agent: //p' cookies.txt)
curl -b cookies.txt -A "$ua" https://protected-site.com/api/data
```

## Commands

### `arcesse fetch`

Fetch a URL and print the response body to stdout.

```bash
arcesse fetch https://example.com
arcesse fetch -X POST -d "key=value" https://example.com/api
arcesse fetch -H "Accept: application/json" https://example.com
arcesse fetch -o page.html https://example.com

# File downloads are auto-detected — saves with the suggested filename
arcesse fetch https://example.com/files/report.pdf
arcesse fetch -o report.pdf https://example.com/files/report.pdf
```

| Flag | Short | Description |
|------|-------|-------------|
| `--method` | `-X` | HTTP method (GET or POST) |
| `--header` | `-H` | Request header (`Name: Value`), repeatable |
| `--data` | `-d` | POST body |
| `--output` | `-o` | Write to file instead of stdout |
| `--timeout` | `-t` | Timeout in milliseconds |
| `--backend-url` | `-b` | Backend service URL |
| `--session` | `-s` | Session ID (FlareSolverr only) |
| `--debug` | | Log details of this request, with the URL, in the backend |
| `--cookies-dir` | | Reuse and save the cookies of each host in this directory |

### `arcesse read`

Fetch a URL and convert to readable markdown text (via html2text).

```bash
arcesse read https://example.com
arcesse read -o page.md https://example.com
```

| Flag | Short | Description |
|------|-------|-------------|
| `--output` | `-o` | Write to file instead of stdout |
| `--timeout` | `-t` | Timeout in milliseconds |
| `--backend-url` | `-b` | Backend service URL |
| `--session` | `-s` | Session ID (FlareSolverr only) |
| `--debug` | | Log details of this request, with the URL, in the backend |
| `--cookies-dir` | | Reuse and save the cookies of each host in this directory |

### `arcesse cookies`

Solve a Cloudflare challenge and print cookies.

```bash
# Netscape cookie jar format (default, compatible with curl -b)
arcesse cookies https://protected-site.com > cookies.txt

# JSON format
arcesse cookies -f json https://protected-site.com
```

Cloudflare accepts the cookies only together with the User-Agent of the browser that got them. The User-Agent can change with every run. `arcesse cookies` prints it to stderr, and writes it as a `# User-Agent:` comment in the Netscape file.

Cloudflare does not always issue a `cf_clearance` cookie. A site can have no challenge, or accept the other cookies. `arcesse cookies` prints a note when `cf_clearance` is missing.

| Flag | Short | Description |
|------|-------|-------------|
| `--format` | `-f` | Output format: `netscape` (default) or `json` |
| `--timeout` | `-t` | Timeout in milliseconds |
| `--backend-url` | `-b` | Backend service URL |
| `--session` | `-s` | Session ID (FlareSolverr only) |
| `--debug` | | Log details of this request, with the URL, in the backend |
| `--cookies-dir` | | Reuse and save the cookies of each host in this directory |

## Configuration

| Setting | Env var | Default |
|---------|---------|---------|
| Backend URL | `ARCESSE_BACKEND_URL` | `http://localhost:8191` |
| Timeout | `ARCESSE_TIMEOUT` | `60000` (ms) |
| Cookie directory | `ARCESSE_COOKIES_DIR` | none, keep no cookies |

CLI flags override env vars, which override defaults.

## Reusing cookies

By default every request starts with a clean browser and solves the challenge again. With a cookie directory, arcesse keeps the cookies between requests:

```bash
arcesse read --cookies-dir ~/.cache/arcesse https://protected-site.com/page/1
arcesse read --cookies-dir ~/.cache/arcesse https://protected-site.com/page/2  # no new challenge
```

Each host has one file, `<host>.txt`, with its cookies and the User-Agent. The client sends both to the service, and the service starts a browser with the same User-Agent. When the cookies are no longer valid, the service solves the challenge again, and the client saves the new cookies. The files are in the Netscape format, so curl can use them too.

The file names show which hosts you visited, and a site can recognize you between requests. Delete the file of a host to start clean.

## Backend

The default backend is a custom [Camoufox](https://camoufox.com/)-based service (`service/`) with WebGL spoofing, browser fingerprint randomization, and origin warm-up to bypass bot detection. It speaks the FlareSolverr v3 API.

[FlareSolverr](https://github.com/FlareSolverr/FlareSolverr) and [Byparr](https://github.com/ThePhaseless/Byparr) are available as optional profiles:

```bash
docker compose up -d                          # Camoufox (default, port 8191)
docker compose --profile flaresolverr up -d   # FlareSolverr (port 8192)
docker compose --profile byparr up -d         # Byparr (port 8193)

# Use an alternative backend
arcesse --backend-url http://localhost:8192 fetch https://example.com
```

Ports are configurable via `.env` or environment variables: `CAMOUFOX_PORT`, `FLARESOLVERR_PORT`, `BYPARR_PORT`.

The Camoufox service does not log the URLs that it fetches. To see them, and full error details, pass `--debug` to one `arcesse` command, or set `CAMOUFOX_LOG_LEVEL=debug` for all requests. Read the log with `docker logs arcesse-camoufox`.

The Python packages of the service are pinned in `service/uv.lock`, and the browser build is pinned in `service/install_browser.py`.

The backend architecture is pluggable — see `src/arcesse/backends/base.py` for the protocol that backends implement.

## Requirements

- Python 3.11+
- Docker (for the backend)
- [uv](https://docs.astral.sh/uv/) (recommended for installation)
