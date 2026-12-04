"""Serving the built front end from / (spec section 3).

Registered after every API router so the API's own paths win. Anything that is
not under an API prefix and not a real file gets index.html, which is what lets
a bookmarked or refreshed page load; an unknown path under an API prefix is a
JSON 404, not a page of HTML that a fetch() then fails to parse.

The page is served no-cache wherever it is served from, so a browser always
asks for the newest one after a deploy; its hashed assets are cached for a year
(core/headers.py).
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles


NO_CACHE = {"Cache-Control": "no-cache"}


def mount_frontend(app: FastAPI, dist: Path, api_prefixes: frozenset[str]) -> None:
    dist = dist.resolve()
    index = dist / "index.html"

    def page() -> FileResponse:
        return FileResponse(index, media_type="text/html", headers=NO_CACHE)

    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    # HEAD as well as GET: uptime monitors and Cloudflare's own probes send it.
    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    def frontend_index():
        return page()

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def frontend_fallback(path: str):
        if path.split("/", 1)[0] in api_prefixes:
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        try:
            candidate = (dist / path).resolve()
            # Only real files inside dist: resolve() keeps a ../ from walking out.
            found = candidate.is_file() and candidate.is_relative_to(dist) and candidate != index
        except (OSError, ValueError):     # a null byte, a name too long for the disk
            found = False
        return FileResponse(candidate) if found else page()
