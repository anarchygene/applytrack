"""Generate pydantic models for the ApplyTrack API from its committed OpenAPI document.

Zod publishes an input and an output variant of each schema; the MCP server only reads
responses, so only the output schemas (names without the `Input` suffix) are generated.

Run with `uv run python -m scripts.gen_models`. CI runs it and fails if the result differs
from the committed `src/applytrack_mcp/models.py` (constitution Principle I).
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OPENAPI = ROOT.parent / "api" / "openapi.json"
OUTPUT = ROOT / "src" / "applytrack_mcp" / "models.py"
HEADER = "# GENERATED from apps/api/openapi.json by `uv run python -m scripts.gen_models`. Do not edit."


def output_schemas(document: dict[str, object]) -> dict[str, object]:
    components = document["components"]
    assert isinstance(components, dict)
    schemas = components["schemas"]
    assert isinstance(schemas, dict)
    kept = {name: schema for name, schema in schemas.items() if not name.endswith("Input")}
    return {
        "openapi": document["openapi"],
        "info": document["info"],
        "paths": {},
        "components": {"schemas": kept},
    }


def main() -> None:
    document = json.loads(OPENAPI.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "openapi.json"
        source.write_text(json.dumps(output_schemas(document)), encoding="utf-8")
        subprocess.run(
            [
                sys.executable,
                "-m",
                "datamodel_code_generator",
                "--input",
                str(source),
                "--input-file-type",
                "openapi",
                "--output",
                str(OUTPUT),
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--target-python-version",
                "3.12",
                "--snake-case-field",
                "--use-annotated",
                "--use-standard-collections",
                "--use-union-operator",
                "--use-schema-description",
                "--use-title-as-name",
                "--disable-timestamp",
                # Ignore unknown response fields so a newer API does not break an older server.
                "--extra-fields",
                "ignore",
                "--formatters",
                "ruff-check",
                "ruff-format",
                "--custom-file-header",
                HEADER,
            ],
            check=True,
        )
    # Normalise line endings so the file is identical on Windows and Linux.
    OUTPUT.write_bytes(OUTPUT.read_bytes().replace(b"\r\n", b"\n"))
    print(f"wrote {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
