"""Read the first lines of a few files to find PM names before registration; no DB, network or logging."""
import json
from pathlib import Path
import re
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api.catalog_worker import contained
from parsing import catalog
from parsing.profile import ParsingProfile
from parsing import debug_log

MAX_FILES = 20
MAX_LINES = 200
HEAD_BYTES = 256 * 1024
MAX_EVIDENCE = 3


def candidates(data):
    profile = ParsingProfile.model_validate(data['profile'])
    template = data['template']
    base = catalog.root_dir(template)
    if not stat.S_ISDIR(base.stat().st_mode):
        raise FileNotFoundError('Missing root.')
    headers = {}
    for kind in profile.log_types:
        regex = re.compile(kind.header.regex)
        if 'module' in regex.groupindex:
            headers[kind.log_type] = regex
    if not headers:
        raise ValueError('Profile has no module group.')
    files = catalog.list_files(template, data['target_date'], profile, 'candidate')[:MAX_FILES]
    found = {}
    lines = 0
    for file in files:
        path = base / file.source_file
        contained(path, base)
        with path.open('rb') as stream:
            head = stream.read(HEAD_BYTES)
        # Same row numbering as the parsing engine (split on \n). Drop the empty tail after a final
        # newline, and a row cut mid-line by the byte budget.
        rows = head.split(b'\n')
        if len(head) == HEAD_BYTES or rows[-1] == b'':
            rows = rows[:-1]
        # A classified file uses its own header; an unknown file tries every header.
        order = [headers[file.log_type]] if file.log_type in headers else list(headers.values())
        for line_no, raw in enumerate(rows[:MAX_LINES], 1):
            lines += 1
            text = raw.rstrip(b'\r').decode('utf-8', 'replace')
            if line_no == 1:
                text = text.lstrip('﻿')
            match = next((m for m in (regex.match(text) for regex in order) if m and m['module']), None)
            if match is None:
                continue
            # The exact text in the log: registration must match it character for character.
            entry = found.setdefault(match['module'], {'pm': match['module'], 'line_count': 0, 'evidence': []})
            entry['line_count'] += 1
            if len(entry['evidence']) < MAX_EVIDENCE:
                entry['evidence'].append({'source_file': file.source_file, 'line_no': line_no})
    items = sorted(found.values(), key=lambda item: (-item['line_count'], item['pm']))
    state = 'none' if not items else 'single' if len(items) == 1 else 'multiple'
    return {'state': state, 'candidates': items, 'sampled_files': len(files), 'sampled_lines': lines}


def main():
    try:
        data = json.loads(sys.stdin.buffer.read(8 * 1024 * 1024 + 1))
        output = {'data': candidates(data)}
    except PermissionError:
        output = {'error': 'denied'}
    except (FileNotFoundError, NotADirectoryError):
        output = {'error': 'missing'}
    except (ValueError, TypeError, KeyError):
        output = {'error': 'invalid'}
    except Exception:
        debug_log.exception('pm_candidate_worker')
        output = {'error': 'unavailable'}
    sys.stdout.buffer.write(json.dumps(output, ensure_ascii=True).encode('ascii'))


if __name__ == '__main__':
    main()
