"""Run Toby against one completed backend job/incident in a local result DB.

Run from the repository root. The live model key is read from the environment;
never pass a credential on the command line or write it to the output.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from api.toby_adapter import TobyStorageAdapter  # noqa: E402
from ai.toby.incident_analyzer import GMS_ENDPOINT  # noqa: E402
from storage import Database, DatabaseSettings  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analyze a stored backend incident with Toby")
    parser.add_argument("--result-directory", type=Path, required=True)
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--incident-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--base-url", default=GMS_ENDPOINT)
    parser.add_argument("--model", default="gpt-4o")
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.rounds < 1 or args.rounds > 20:
        parser.error("--rounds must be between 1 and 20")
    if args.output.exists():
        parser.error("--output must name a new file")
    with Database(DatabaseSettings(args.result_directory)) as database:
        result = TobyStorageAdapter(database).analyze(
            args.job_id, args.incident_id, base_url=args.base_url,
            model=args.model, dry_run=args.dry_run, rounds=args.rounds)
    # Exact prompts and model responses contain potentially sensitive raw logs.
    # They remain in memory for validation and are omitted from this export.
    exported = {key: value for key, value in result.items() if key != "private_prompt_audit"}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(exported, stream, ensure_ascii=False, indent=2, default=str)
        stream.write("\n")
    print(json.dumps({"status": result["status"], "output": str(args.output.resolve()),
                      "llm_calls": len(result.get("api_calls", []))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
