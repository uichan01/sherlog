"""미리보기 API 연결판 시드 (S15P31B107-253).

api 컨테이너는 결과 DB 볼륨이 없어 BE가 바뀌는 배포마다 빈 DB로 시작한다. 그때마다 팀원이 손으로 등록하지 않도록
합성 사이트(/data/logs)의 모듈 Module1~3 · 설비별 알람 · `합성 사이트` 프로파일(검증 · 승인)을 앱 API로 넣는다.
화면과 같은 API를 쓰므로 BE 검사를 그대로 거친다. 이미 등록된 것이 있으면 그 부분은 건드리지 않는다.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from api.catalog_service import DEFAULT_PROFILE

BASE = 'http://127.0.0.1:8000/api'
SOURCE = {'source_type': 'SYNTHETIC', 'masking_scope': '합성 데이터'}


def log(message):
    print(f'SHERLOG seed: {message}', file=sys.stderr, flush=True)


def call(method, path, body=None, etag=None):
    headers = {'X-Sherlog-Session': os.environ['SHERLOG_SESSION'], 'Content-Type': 'application/json'}
    if etag:
        headers['If-Match'] = etag
    request = urllib.request.Request(BASE + path, method=method, headers=headers,
                                     data=None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read() or 'null'), response.headers.get('etag')


def wait_ready(seconds=60):
    for _ in range(seconds):
        try:
            call('GET', '/health')
            return
        except (OSError, urllib.error.URLError):
            time.sleep(1)
    raise RuntimeError('BE가 준비되지 않았습니다.')


def seed_modules(logs):
    settings, etag = call('GET', '/settings')
    if settings['modules']:
        log('모듈이 이미 있어 건너뜀')
        return settings
    pms = sorted((name for name in os.listdir(os.path.join(logs, first_date(logs))) if re.fullmatch(r'PM\d+', name)),
                 key=lambda name: int(name[2:]))
    for name in pms:
        n = name[2:]
        settings['modules'].append({'module_id': None, 'equipment_id': f'ETCH-{int(n):02d}', 'pm': f'Module{n}', 'aliases': [name],
                                    'root': {'path_template': os.path.join(logs, '{날짜}', name), **SOURCE},
                                    'default_profile_version': None, 'default_baselines': []})
        settings['alarm_roots'][f'ETCH-{int(n):02d}'] = {'path_template': os.path.join(logs, f'Module{n}_alarm', '{날짜}.log'), **SOURCE}
    settings, _ = call('PUT', '/settings', settings, etag)
    log(f'모듈 {len(pms)}개 · 알람 {len(pms)}개 등록')
    return settings


def seed_profile(logs, settings):
    profiles, _ = call('GET', '/profiles')
    if profiles['items'] or not settings['modules']:
        log('프로파일이 이미 있어 건너뜀')
        return
    with open(DEFAULT_PROFILE, encoding='utf-8') as file:
        profile = json.load(file)
    profile.update(name='합성 사이트', version=1, status='draft', source='manual',
                   description='미리보기 시드: 합성 사이트(/data/logs)용. 규칙은 backend/parsing/profiles/dummy_etch.json')
    created, etag = call('POST', '/profiles', {'profile': profile})
    version = urllib.parse.quote(created['profile_version'])
    selection = {'module_id': settings['modules'][0]['module_id'], 'target_date': first_date(logs)}
    report, etag = call('POST', f'/profiles/validate?profile_version={version}',
                        {'selection': selection, 'allow_alarm_unavailable': False}, etag)
    if not report['report']['can_proceed']:
        log('표본 검증을 통과하지 못해 초안으로 둠')
        return
    call('POST', f'/profiles/approve?profile_version={version}', etag=etag)
    current, etag = call('GET', '/settings')
    for module in current['modules']:
        module['default_profile_version'] = module['default_profile_version'] or created['profile_version']
    call('PUT', '/settings', current, etag)
    log(f'프로파일 {created["profile_version"]} 승인 · 모듈 기본값 지정')


def first_date(logs):
    return min(name for name in os.listdir(logs) if re.fullmatch(r'\d{8}', name))


def seed(logs=None):
    """실패해도 BE는 계속 뜬다. 이유는 컨테이너 로그(docker compose logs api)에 남는다."""
    logs = logs or os.environ.get('SHERLOG_SEED_LOGS', '/data/logs')
    try:
        wait_ready()
        seed_profile(logs, seed_modules(logs))
    except Exception as error:  # noqa: BLE001 - 시드는 편의 기능이라 BE 기동을 막지 않는다
        detail = error.read().decode(errors='replace')[:300] if isinstance(error, urllib.error.HTTPError) else error
        log(f'실패 — 화면에서 직접 등록할 수 있습니다: {detail}')
