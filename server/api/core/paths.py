"""The path a request is routed on, worked out the way Starlette does it.

Behind a proxy that mounts the app under a prefix (uvicorn --root-path), the
request's path still starts with that prefix, and Starlette strips it only to
route. Anything that decides by path - which prefix the login guards, which
paths Access exempts, which responses are cached - must look past it too, or a
prefix would walk straight past the login.
"""

from __future__ import annotations


def route_path(scope: dict) -> str:
    path: str = scope.get("path", "")
    root_path: str = scope.get("root_path", "") or ""
    if not root_path or not path.startswith(root_path):
        return path
    if path == root_path:
        return ""
    if path[len(root_path)] == "/":
        return path[len(root_path):]
    return path
