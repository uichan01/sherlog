"""One isolated Toby investigation. Private payload files are owned by the parent."""
import json
from pathlib import Path
import sqlite3
import sys

from ai.toby.incident_analyzer import request_audit
from ai.toby.service import analyze_incident_from_db
from ai.toby.failures import failure_code
from parsing import debug_log


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stdin.reconfigure(encoding='utf-8')
    folder = Path(sys.argv[1])
    args = json.loads((folder / 'input.json').read_text(encoding='utf-8'))
    auth_frame = sys.stdin.readline(8193)
    if len(auth_frame) > 8192 or not auth_frame.endswith('\n'):
        raise ValueError('Invalid private auth frame')
    auth = json.loads(auth_frame)
    if (set(auth) != {'type', 'api_key'} or auth['type'] != 'auth'
            or (auth['api_key'] is not None and not isinstance(auth['api_key'], str))):
        raise ValueError('Invalid private auth frame')
    def count(model, messages):
        print(json.dumps(dict(model=model, messages=messages), ensure_ascii=True), flush=True)
        result = json.loads(sys.stdin.readline())
        if type(result.get('tokens')) is not int:
            raise ValueError('Tokenizer unavailable')
        return result['tokens']
    db = sqlite3.connect((folder / 'snapshot.db').as_uri() + '?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    try:
        audit = []
        with request_audit(audit, count_tokens=count, api_key=auth['api_key'], deadline=args.get('deadline')):
            result = analyze_incident_from_db(db, args['incident'], args['normal'],
                base_url=args['base_url'], model=args['model'], rounds=args['rounds'])
        result['private_prompt_audit'] = audit
        (folder / 'result.json').write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
    except Exception as error:
        debug_log.exception('toby_worker')
        # Never print exception text: remote responses can contain credentials.
        (folder / 'error.json').write_text(json.dumps({'code': failure_code(error)}), encoding='utf-8')
        return 1
    finally:
        db.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
