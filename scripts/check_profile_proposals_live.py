"""Synthetic files -> standard BE bootstrap -> actual model -> validated profile draft.

Requires --live. No profile/result rows are injected. The private key is read
locally and passed only over stdin, never argv, prompts or saved reports.
"""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import queue
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]


def save(output, name, data):
    (output / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def credentials(path):
    if path:
        values = re.findall(r'(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{24,}(?![A-Za-z0-9_-])',
                            path.read_text(encoding='utf-8-sig'))
        if len(values) != 1:
            raise ValueError('Expected one credential in the local key file')
        return values[0]
    key = os.environ.get('GMS_API_KEY')
    if not key:
        raise ValueError('Supply --key-file or GMS_API_KEY')
    return key


@contextmanager
def backend(output, base_url, model, key):
    env = dict(os.environ)
    env.pop('GMS_API_KEY', None)
    env.pop('OPENAI_API_KEY', None)
    process = subprocess.Popen([sys.executable, '-m', 'api'], cwd=ROOT / 'backend', env=env,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding='utf-8', creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    ready, errors = queue.Queue(), []
    threading.Thread(target=lambda: [ready.put(line) for line in process.stdout], daemon=True).start()
    error_reader = threading.Thread(target=lambda: errors.extend(process.stderr.readlines()), daemon=True)
    error_reader.start()
    session = secrets.token_urlsafe(32)
    try:
        process.stdin.write(json.dumps(dict(session=session, result_directory=str(output / 'results'),
            ai=dict(base_url=base_url, model=model, api_key=key))) + '\n')
        process.stdin.flush()
        result = json.loads(ready.get(timeout=20))
        if result.get('type') != 'ready':
            raise RuntimeError('BE did not report ready')
        with httpx.Client(base_url=f'http://127.0.0.1:{result["port"]}', timeout=150,
                          trust_env=False, headers={'X-Sherlog-Session': session}) as client:
            yield client
    finally:
        if process.poll() is None:
            try:
                process.stdin.write('{"type":"shutdown"}\n')
                process.stdin.flush()
                process.stdin.close()
                process.wait(timeout=20)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
                process.wait(timeout=5)
        error_reader.join(timeout=3)
        (output / 'backend.stderr.txt').write_text(''.join(errors).replace(key, '[REDACTED]'), encoding='utf-8')


def checked(response, status=200):
    if response.status_code != status:
        raise RuntimeError(f'BE HTTP {response.status_code}; inspect saved response')
    return response.json()


def quality(report):
    kinds = [{key: item[key] for key in ('log_type', 'total', 'passed', 'rate', 'verdict', 'event_counts', 'failed_files')}
             for item in report['log_types']]
    return dict(max_lines_per_file=report['max_lines'], kinds=kinds,
                passed=sum(item['passed'] for item in kinds), total=sum(item['total'] for item in kinds),
                coverage_scope='representative_files_up_to_max_lines_per_file',
                all_checked_lines_passed=all(item['verdict'] == 'all' and not item['failed_files'] for item in kinds)
                    and not report['unknown_files'] and not report['ambiguous_files'],
                unknown_files=report['unknown_files'], ambiguous_files=report['ambiguous_files'])


def run(args, key):
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    inputs = []
    for value in args.file:
        kind, relative = value.split(':', 1)
        inputs.append(dict(source_root=args.pm, source_file=relative, log_type=kind))
    summary = dict(model=args.model, status='started', source='synthetic files',
                   logs=str(args.logs.resolve()), target_date=args.date, files=inputs)
    save(output, 'summary.json', summary)
    began = time.monotonic()
    with backend(output, args.base_url, args.model, key) as client:
        settings = client.get('/api/settings')
        data = checked(settings)
        data.update(modules=[dict(module_id=None, equipment_id='PROFILE-SYNTHETIC', pm=args.pm, aliases=[],
            root=dict(path_template=str(args.logs.resolve() / '{날짜}'), source_type='SYNTHETIC', masking_scope='synthetic'),
            default_profile_version=None, default_baselines=[])], alarm_roots={}, default_module_id=None)
        data['defaults']['ai_enabled'] = True
        settings = client.put('/api/settings', json=data, headers={'If-Match': settings.headers['etag']})
        module = checked(settings)['modules'][0]['module_id']
        body = dict(name=args.name, version=1,
                    samples=dict(module_id=module, target_date=args.date, files=inputs))
        save(output, 'request.json', body)
        print('Calling profile proposal API with the real model...', flush=True)
        requested = time.monotonic()
        result = client.post('/api/profiles/proposals', json=body)
        summary.update(http_status=result.status_code, proposal_seconds=round(time.monotonic()-requested, 3))
        response = result.json()
        if key in result.text:
            raise RuntimeError('Credential found in response')
        save(output, 'response.json', response)
        if result.status_code != 201:
            summary.update(status='failed', error=response.get('error'), elapsed_seconds=round(time.monotonic()-began, 3))
        else:
            draft = checked(result, 201)
            readback = checked(client.get(result.headers['location']))
            assert readback == draft and draft['profile']['status'] == 'draft'
            save(output, 'profile.json', draft['profile'])
            version = draft['profile_version']
            print('Draft stored; validating generated rules against source files...', flush=True)
            validation = client.post('/api/profiles/validate', params={'profile_version': version},
                headers={'If-Match': result.headers['etag']},
                json=dict(selection=dict(module_id=module, target_date=args.date), allow_alarm_unavailable=False))
            save(output, 'validation.json', validation.json())
            record = checked(client.get('/api/profiles/detail', params={'profile_version': version}))
            assert record['profile']['status'] != 'approved'
            summary.update(status='completed' if validation.status_code == 200 else 'validation_failed',
                validation_status=validation.status_code, profile_version=version, approved=False,
                final_profile_status=record['profile']['status'], generation=draft['generation'],
                elapsed_seconds=round(time.monotonic()-began, 3))
            if validation.status_code == 200:
                summary['quality'] = quality(validation.json()['report'])
        save(output, 'summary.json', summary)
    with sqlite3.connect(output / 'results' / 'sherlog.db') as db:
        summary['stored_rows'] = {table: db.execute('SELECT count(*) FROM ' + table).fetchone()[0]
                                  for table in ('parsing_profile', 'analysis_job', 'ai_analysis')}
    save(output, 'summary.json', summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--logs', type=Path, required=True, help='Synthetic root containing date folders')
    parser.add_argument('--date', required=True)
    parser.add_argument('--file', action='append', required=True, help='log_type:relative/path; repeat per file')
    parser.add_argument('--pm', default='Module1')
    parser.add_argument('--name', default='live-generated')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--key-file', type=Path)
    parser.add_argument('--base-url', default='https://gms.ssafy.io/gmsapi/api.openai.com/v1')
    parser.add_argument('--model', default='gpt-4o')
    parser.add_argument('--live', action='store_true')
    args = parser.parse_args()
    if not args.live:
        parser.error('Pass --live to authorize actual model calls on synthetic input')
    key = credentials(args.key_file)
    try:
        summary = run(args, key)
        print(json.dumps({k: summary.get(k) for k in ('status', 'http_status', 'proposal_seconds', 'stored_rows', 'quality')}, ensure_ascii=False))
        if summary['status'] != 'completed':
            return 1
        return 0 if summary['quality']['all_checked_lines_passed'] else 2
    except Exception as exc:
        print((type(exc).__name__ + ': ' + str(exc)).replace(key, '[REDACTED]'), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
