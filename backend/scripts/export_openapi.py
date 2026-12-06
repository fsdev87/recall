"""Export the API's OpenAPI schema and a Markdown reference from it (A4, E5).

    python scripts/export_openapi.py

Writes docs/a4/openapi.json and docs/a4/API.md. Needs no database or keys: it only builds the app.
"""

import json
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DATABASE_URL", "sqlite://")

from app.main import app  # noqa: E402

OUT = BACKEND.parent / "docs" / "a4"
INTRO = """# Recall API reference

Generated from the running code by `backend/scripts/export_openapi.py`; the machine-readable schema is
[`openapi.json`](openapi.json) (open it in https://editor.swagger.io, or browse `/docs` on a running API).

Base URL in production: `https://recall-api-us.onrender.com`. Every route except `/health` and `/auth/*`
needs `Authorization: Bearer <token>` from `POST /auth/login` or `POST /auth/signup` when accounts are on
(D89). File links (`/entries/{id}/audio`, `/image`) also accept `?token=`. `/jobs/*` need the
`X-Jobs-Secret` header instead. Errors are JSON `{"detail": "..."}` with a 4xx or 5xx status.
"""


def schema_name(ref: dict | None) -> str:
    if not ref:
        return ""
    if "$ref" in ref:
        return "`" + ref["$ref"].split("/")[-1] + "`"
    if ref.get("type") == "array" and "items" in ref:
        return f"list of {schema_name(ref['items'])}"
    return ref.get("type", "")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    spec = app.openapi()
    (OUT / "openapi.json").write_text(json.dumps(spec, indent=1), encoding="utf-8")
    by_tag: dict[str, list[str]] = {}
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            tag = (op.get("tags") or ["other"])[0]
            params = [p["name"] for p in op.get("parameters", []) if p.get("in") == "query"]
            body = (op.get("requestBody") or {}).get("content", {})
            body_schema = next(iter(body.values()), {}).get("schema") if body else None
            ok = next((code for code in op.get("responses", {}) if code.startswith("2")), "")
            response = ((op.get("responses", {}).get(ok) or {}).get("content") or {}).get("application/json", {}).get("schema")
            doc = (op.get("description") or op.get("summary") or "").strip().splitlines()[0] if (op.get("description") or op.get("summary")) else ""
            row = (f"| `{method.upper()}` | `{path}` | {doc.replace('|', '/')} | "
                   f"{', '.join(f'`{p}`' for p in params)} | {schema_name(body_schema)} | {ok} {schema_name(response)} |")
            by_tag.setdefault(tag, []).append(row)
    lines = [INTRO]
    for tag in sorted(by_tag):
        lines += [f"\n## {tag}\n", "| method | path | what it does | query | body | success |", "|---|---|---|---|---|---|", *by_tag[tag]]
    lines += ["\n## Schemas\n", "Request and response models are listed under `components.schemas` in `openapi.json`."]
    (OUT / "API.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{sum(len(v) for v in by_tag.values())} operations in {len(by_tag)} groups")
    return 0


if __name__ == "__main__":
    sys.exit(main())
