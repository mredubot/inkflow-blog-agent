#!/usr/bin/env python3
"""Export and validate strict Pydantic JSON Schemas for all InkFlow tools and agent handoffs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from inkflow.schemas.models import SCHEMA_REGISTRY, export_all_json_schemas


def validate_exported_schemas(schemas: dict[str, dict]) -> list[str]:
    """Verify every registered contract enforces strict JSON schema constraints."""
    errors: list[str] = []
    for name in SCHEMA_REGISTRY:
        if name not in schemas:
            errors.append(f"Missing schema definition for '{name}'.")
            continue
        schema = schemas[name]
        if schema.get("type") != "object":
            errors.append(f"Schema '{name}' must have root type 'object'.")
        if schema.get("additionalProperties") is not False:
            errors.append(
                f"Schema '{name}' must set additionalProperties=false (ConfigDict(extra='forbid'))."
            )
        if not schema.get("properties"):
            errors.append(f"Schema '{name}' must declare explicit properties.")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Export or validate InkFlow JSON Schemas.")
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Validate exported schemas in-memory without failing on formatting diffs.",
    )
    args = parser.parse_args()

    schemas = export_all_json_schemas()
    errors = validate_exported_schemas(schemas)
    if errors:
        for err in errors:
            sys.stderr.write(f"SCHEMA ERROR: {err}\n")
        return 1

    if args.validate:
        return 0

    repo_root = Path(__file__).resolve().parent.parent
    out_dir = repo_root / "schemas"
    out_dir.mkdir(parents=True, exist_ok=True)
    bundle_path = out_dir / "inkflow_contracts.schema.json"
    bundle_path.write_text(
        json.dumps(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "title": "InkFlow Tool and Agent Contract Bundle",
                "version": "1.0.0",
                "definitions": schemas,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
