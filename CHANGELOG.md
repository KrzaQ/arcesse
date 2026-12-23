# Changelog

Each version has a git tag `vX.Y.Z`. Before 1.0, a change of the middle number
can change the behavior that scripts depend on.

## 0.4.0 - 2026-12-23

### Added

- `--cookies-dir` and `ARCESSE_COOKIES_DIR` reuse and save the cookies of each host.
- `--debug` logs the details of one request in the service.
- `arcesse cookies` gives the User-Agent that belongs to the cookies.
- The service accepts `cookies`, `userAgent` and `debug` in a request.

### Changed

- A Cloudflare challenge that does not clear is now an error with exit code 1.
  Before, arcesse returned the challenge page as a success.
- The service opens the URL again every 10 seconds while a challenge is stuck.
- The service log no longer shows URLs and filenames by default.
- The Python packages of the service and the browser build are pinned.

### Fixed

- Parallel requests no longer close the browser of each other.
- curl no longer drops session cookies from the Netscape file.

## 0.3.0 - 2026-02-24

- Detect file downloads and save them.

## 0.2.0 - 2026-02-24

- Add `arcesse read`.
- Add the Camoufox service as the default backend.

## 0.1.0 - 2026-02-24

- First version, with FlareSolverr as the backend.
