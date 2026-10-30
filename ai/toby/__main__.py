"""Run Toby as ``python -m ai.toby`` from the repository root."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .service import DEFAULT_GMS_ENDPOINT, run_pipeline


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze one rule-selected incident")
    parser.add_argument("--target", type=Path, required=True, help="Directory of target .log files")
    parser.add_argument("--normal", type=Path, help="Optional user-selected normal .log directory")
    parser.add_argument("--output", type=Path, required=True, help="New, empty result directory")
    parser.add_argument("--incident", help="incident_id from an earlier incidents.json")
    parser.add_argument("--base-url", default=os.getenv("OPENAI_BASE_URL"))
    parser.add_argument("--model", default=os.getenv("OPENAI_MODEL"))
    parser.add_argument("--gms", action="store_true", help="Use GMS endpoint and GMS_API_KEY")
    parser.add_argument("--dry-run", action="store_true", help="No LLM request")
    args = parser.parse_args()
    result = run_pipeline(
        args.target, args.output, normal_logs=args.normal,
        incident_id=args.incident,
        base_url=DEFAULT_GMS_ENDPOINT if args.gms else args.base_url,
        model=args.model or ("gpt-4o" if args.gms else None),
        dry_run=args.dry_run,
    )
    print(json.dumps({"status": result["status"],
                      "incident": result.get("incident"),
                      "incident_count": result["incident_count"],
                      "output": str(args.output.resolve())},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
