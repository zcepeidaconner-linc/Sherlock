"""Print the API's OpenAPI schema: python -m server.api.openapi

`make types` turns it into web/src/lib/api.types.ts, and CI fails when that
file no longer matches the routes.
"""

from __future__ import annotations

import json
import sys

from .main import create_app


def main() -> None:
    json.dump(create_app().openapi(), sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
