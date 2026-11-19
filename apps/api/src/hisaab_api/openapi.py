"""Print the API's OpenAPI document: `python -m hisaab_api.openapi > apps/web/src/api/openapi.json`.

The web app's TypeScript types are generated from it (`make types`), so the Pydantic schemas in
`hisaab_schemas.api` stay the single source of truth. A test fails if the committed copy is stale.
"""

import json
import sys

from hisaab_api.main import app


def document() -> str:
    return json.dumps(app.openapi(), indent=2) + "\n"


if __name__ == "__main__":
    sys.stdout.buffer.write(document().encode())  # LF, even on Windows
