"""Disposable generated-regex worker; stdin/stdout only, no raw log files written."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from parsing.profile import ParsingProfile
from parsing.proposal_validation import check_sample
from parsing.sampling import LogSample


def main():
    try:
        raw = sys.stdin.buffer.read(8 * 1024 * 1024 + 1)
        if len(raw) > 8 * 1024 * 1024:
            raise ValueError('budget')
        data = json.loads(raw)
        result = check_sample(LogSample.model_validate(data['sample']),
                              ParsingProfile.model_validate(data['profile']), data.get('protected'),
                              context=data.get('context'))
        wire = json.dumps(result, ensure_ascii=True, allow_nan=False).encode('ascii')
        if len(wire) > 8 * 1024 * 1024:
            raise ValueError('budget')
        sys.stdout.buffer.write(wire)
    except Exception:
        sys.stdout.buffer.write(b'{"error":"validation_failed"}')


if __name__ == '__main__':
    main()
