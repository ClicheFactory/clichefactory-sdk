"""Refresh tests/fixtures/public_openapi.json, the snapshot the agent docs are checked against.

    uv run python scripts/update_openapi_snapshot.py                 # from https://api.clichefactory.com
    uv run python scripts/update_openapi_snapshot.py path/to/openapi.json

The snapshot keeps this repo's tests offline. FactoryServer checks the same
agent docs against the schema it serves, so a change there that breaks a
workflow fails FactoryServer's tests whether or not this snapshot is current.
Refresh it when FactoryServer adds what a workflow needs.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "tests" / "fixtures" / "public_openapi.json"
URL = "https://api.clichefactory.com/openapi.json"


def main() -> None:
    if len(sys.argv) > 1:
        schema = json.loads(Path(sys.argv[1]).read_text())
    else:
        resp = httpx.get(URL, timeout=30)
        resp.raise_for_status()
        schema = resp.json()
    SNAPSHOT.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n")
    print(f"Wrote {SNAPSHOT.relative_to(ROOT)} ({len(schema.get('paths', {}))} paths)")


if __name__ == "__main__":
    main()
