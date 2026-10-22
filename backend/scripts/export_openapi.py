"""Export the FastAPI OpenAPI schema offline (no server, no database).

Production does not serve /openapi.json, so typed clients are generated from this file:

    uv run python scripts/export_openapi.py ../packages/shared/openapi.json
    uv run python scripts/export_openapi.py --check ../packages/shared/openapi.json
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

# Settings require these at import time; nothing connects, so placeholders are enough.
for _key, _value in {
    "DATABASE_URL": "postgresql+asyncpg://openapi:openapi@localhost:5432/openapi",
    "DATABASE_URL_DIRECT": "postgresql://openapi:openapi@localhost:5432/openapi",
    "CLERK_PUBLISHABLE_KEY": "pk_test_openapi",
    "CLERK_SECRET_KEY": "sk_test_openapi",
    "CLERK_JWKS_URL": "https://openapi.clerk.accounts.dev/.well-known/jwks.json",
    "OPENAI_API_KEY": "openapi",
    "ENVIRONMENT": "test",
}.items():
    os.environ.setdefault(_key, _value)


def render() -> str:
    from app.main import app

    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--check", action="store_true", help="fail if output is out of date")
    args = parser.parse_args()

    schema = render()
    if args.check:
        current = args.output.read_text(encoding="utf-8") if args.output.exists() else ""
        if current != schema:
            print(
                f"{args.output} is out of date. Run: "
                f"uv run python scripts/export_openapi.py {args.output}",
                file=sys.stderr,
            )
            return 1
        return 0
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(schema, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
