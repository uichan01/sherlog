"""Manual local smoke check for the whole-period parser (no database or LLM)."""
import argparse
import json
import multiprocessing
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from parsing.catalog import list_files, root_dir
from parsing.full_trial import trial_parse
from parsing.profile import ParsingProfile
from parsing.runner import FileJob


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('profile')
    parser.add_argument('path_template')
    parser.add_argument('date')
    parser.add_argument('pm')
    args = parser.parse_args()
    profile = ParsingProfile.model_validate(json.loads(Path(args.profile).read_text(encoding='utf-8')))
    files = list_files(args.path_template, args.date, profile, args.pm)
    jobs = [FileJob(root_dir(args.path_template) / file.source_file, file, pm=args.pm) for file in files]
    result = trial_parse(jobs, profile, workers=2, timeout_s=60,
                         mp_context=multiprocessing.get_context('spawn'))
    print(json.dumps(result.model_dump(), ensure_ascii=False))


if __name__ == '__main__':
    multiprocessing.freeze_support()
    main()
