"""Validate a planned API contract; never starts a server or touches a user DB.

Install document tooling separately:
  python -m pip install --target .codex-build/api-docs-deps openapi-spec-validator==0.7.2
"""
import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / '.codex-build/api-docs-deps'))
sys.path.insert(0, str(ROOT / 'backend'))
try:
    from jsonschema import Draft202012Validator, FormatChecker
    from openapi_spec_validator import validate
    from pydantic import ValidationError
except ImportError as error:
    raise SystemExit('Install document tooling as described in docs/api/README.md: ' + str(error))
from parsing.models import ParsedEvent, LogFile, DaySummary, FileState, ParseStats
from parsing.profile import ParsingProfile
from parsing.validator import ProfileReport
from parsing.error_dictionary import ErrorDictionary

TARGET = ROOT / 'docs/api'
DATA_MODELS = (ParsedEvent, LogFile, DaySummary, FileState, ParseStats, ParsingProfile, ProfileReport, ErrorDictionary)

def load(path):
    def reject_constant(value):
        raise ValueError('Non-finite JSON number: ' + value)
    return json.loads(path.read_text(encoding='utf-8'), parse_constant=reject_constant)

def normalized(value):
    if isinstance(value, dict):
        return {k: (v.replace('#/$defs/', '#/components/schemas/') if k == '$ref' else normalized(v)) for k,v in value.items()}
    if isinstance(value, list):
        return [normalized(v) for v in value]
    return value

def check_refs(value, root):
    if isinstance(value, dict):
        if '$ref' in value:
            pointer = value['$ref']
            assert pointer.startswith('#/'), 'Only local references are allowed: ' + pointer
            target = root
            for key in pointer[2:].split('/'):
                target = target[key.replace('~1', '/').replace('~0', '~')]
        for child in value.values():
            check_refs(child, root)
    elif isinstance(value, list):
        for child in value:
            check_refs(child, root)

def validator(schema, doc):
    return Draft202012Validator({**schema, 'components': doc['components']}, format_checker=FormatChecker())

def validate_data_nested(value):
    if isinstance(value, dict):
        if {'event_id','source_root','source_file','line_no','parse_status','profile_version'} <= value.keys():
            restored = ParsedEvent.model_validate(value)
            assert restored.ts == value.get('ts'), 'Raw timestamp was changed'
        if {'name','version','status','source','log_types'} <= value.keys():
            ParsingProfile.model_validate(value)
        if {'date','file_count'} <= value.keys():
            DaySummary.model_validate(value)
        if {'profile_version','can_proceed','log_types'} <= value.keys():
            ProfileReport.model_validate(value)
        if {'source_root','source_file','ok','partial','unparsed','elapsed_ms'} <= value.keys():
            ParseStats.model_validate(value)
        for child in value.values():
            validate_data_nested(child)
    elif isinstance(value, list):
        for child in value:
            validate_data_nested(child)

def check_data_schemas(doc):
    schemas = doc['components']['schemas']
    for model in DATA_MODELS:
        exported = model.model_json_schema()
        definitions = exported.pop('$defs', {})
        assert schemas[model.__name__] == normalized(exported), 'DATA schema drift: ' + model.__name__
        for name, definition in definitions.items():
            assert schemas[name] == normalized(definition), 'DATA nested schema drift: ' + name

def check_sql_enums(doc):
    sql = (ROOT / 'backend/storage/schema.sql').read_text(encoding='utf-8')
    schemas = doc['components']['schemas']
    statuses = re.findall(r'CONSTRAINT ck_(?:analysis_job|ai_analysis)_status CHECK\s*\(\s*status\s+IN\s*\(([^)]*)\)', sql)
    extract = lambda text: set(re.findall(r"'([^']+)'", text))
    assert len(statuses) == 2
    assert set(schemas['Job']['properties']['status']['enum']) == extract(statuses[0])
    assert set(schemas['Analysis']['properties']['status']['enum']) == extract(statuses[1])
    for key, name, field in [('pairing_status','Execution','pairing_status'), ('purpose','Analysis','purpose')]:
        match = re.search(r'\b'+key+r'\s+IN\s*\(([^)]*)\)', sql)
        assert match
        assert set(schemas[name]['properties'][field]['enum']) == extract(match.group(1))


def check_runtime_routes(doc):
    """Inspect route metadata without starting lifespan, HTTP or a database."""
    import secrets
    from api import LocalConfig, create_app
    runtime = create_app(LocalConfig(session_token=secrets.token_urlsafe(32))).openapi()
    declared = {operation['operationId']: ('/api' + path, method)
                for path, methods in doc['paths'].items() for method, operation in methods.items()
                if operation['x-implementation'] == 'implemented'}
    actual = {operation['operationId']: (path, method)
              for path, methods in runtime['paths'].items() for method, operation in methods.items()}
    assert actual == declared, 'Runtime routes and implementation markers differ'
    def constraints(value):
        if isinstance(value, dict):
            return {key: constraints(child) for key, child in value.items() if key not in {'title', 'description'}}
        if isinstance(value, list):
            return [constraints(child) for child in value]
        return value
    def dictionary_constraints(value):
        if isinstance(value, dict):
            return {k: dictionary_constraints(v) for k,v in value.items() if not (k == 'default' and v is None)}
        if isinstance(value, list): return [dictionary_constraints(v) for v in value]
        return value
    for name in ('ErrorDictionaryWrite','ErrorDictionaryRecord','ErrorDictionarySummary','ErrorDictionaryPage','ErrorDictionary','ErrorPattern','ErrorCategory'):
        assert dictionary_constraints(constraints(runtime['components']['schemas'][name])) == dictionary_constraints(constraints(doc['components']['schemas'][name])), 'Runtime dictionary schema drift: ' + name
    for name in ('BaselineSelection','BaselineParameters','BaselineParameterCandidate','TrainingSample','RangePolicy','BaselineItemRequest','BaselineCreate','BaselineItem',
                 'BaselinePreview','Baseline','BaselineSummary','BaselineSummaryPage',
                 'ExecutionRef','BaselineCompareRequest','BaselineCell','BaselineComparison',
                 'ModuleGroup','ModuleComparisonRequest','ModuleCell','TopItem','ModuleComparison',
                 'PatchComparisonRequest','PatchIncidentRow','PatchAlarmRow','PatchEventRow','PatchStepRow','PatchComparison'):
        assert constraints(runtime['components']['schemas'][name]) == constraints(doc['components']['schemas'][name]), 'Runtime baseline schema drift: ' + name
    for path in ('/normal-baselines/parameters','/normal-baselines','/normal-baselines/preview','/normal-baselines/{baseline_id}','/normal-baselines/{baseline_id}/compare',
                 '/comparisons/modules','/comparisons/patches'):
        for method, expected in doc['paths'][path].items():
            actual = runtime['paths']['/api'+path][method]
            for key in ('parameters','requestBody','responses'):
                left, right = actual.get(key), expected.get(key)
                if key == 'parameters':
                    left, right = left or [], right or []
                assert constraints(left) == constraints(right), 'Runtime baseline operation drift: ' + path
    for name in ('Settings', 'ModuleConfig', 'RootConfig', 'Policy'):
        assert constraints(runtime['components']['schemas'][name]) == constraints(doc['components']['schemas'][name]), 'Runtime settings schema drift: ' + name
    for name in ('AccessCheck', 'PathTemplateRequest', 'PathTemplateResult', 'PmCandidateRequest', 'LineRef', 'PmCandidate', 'PmCandidateResult', 'PageInfo', 'DateItem', 'DateItemPage', 'LogFilePage'):
        assert constraints(runtime['components']['schemas'][name]) == constraints(doc['components']['schemas'][name]), 'Runtime catalog schema drift: ' + name
    for name in ('Selection','ProfileSummary','ProfileSummaryPage','ProfileRecord','ProfileValidation','ProfileValidationRequest','ProfileDraftWrite','ProfileCreate','SampleFile','SampleSelection','ProfileProposalRequest','ProfileProposalProgress'):
        assert constraints(runtime['components']['schemas'][name]) == constraints(doc['components']['schemas'][name]), 'Runtime profile schema drift: ' + name
    for name in ('BaselineChoice','JobCreate','JobProgress','JobFile','JobFilePage','JobListItem','JobListPage'):
        assert constraints(runtime['components']['schemas'][name]) == constraints(doc['components']['schemas'][name]), 'Runtime job schema drift: ' + name
    for name in ('EventRecord','EventLink','EventDetail','SourceLine','SourceExcerpt'):
        assert constraints(runtime['components']['schemas'][name]) == constraints(doc['components']['schemas'][name]), 'Runtime evidence schema drift: ' + name
    for name in ('AttributeCandidate','AttributeValue','ExecutionAttributes','Duration','Execution','ExecutionPage',
                 'Issue','JobConfig','Job','ParseTotals','Coverage','AlarmBin','WaferTiles','ProcessCounts','JobSummary'):
        assert constraints(runtime['components']['schemas'][name]) == constraints(doc['components']['schemas'][name]), 'Runtime execution schema drift: ' + name
    for name in ('AnalysisCreate','Analysis','AnalysisSummary','AnalysisSummaryPage','AnalysisResponse','AnalysisUsage','Citation','EvidenceRef','CitedText','StatisticRef','EventNumber','IncidentNumber','ExecutionNumber','BaselineNumber','ExecutionState'):
        assert constraints(runtime['components']['schemas'][name]) == constraints(doc['components']['schemas'][name]), 'Runtime analysis schema drift: '+name
    for name in ('TobyExplanation', 'TobyDeviationMetric', 'TobyDeviationExplanation', 'TobySelectedObservation',
                 'TobyFinding', 'TobyCauseCandidate', 'TobyParallelAssessment',
                 'TobySource', 'TobyRetrievalHistory', 'TobyToolCall', 'TobyToolArguments',
                 'TobyInputQuality', 'TobyUnpositionedSource', 'TobyFileNeighbor'):
        assert constraints(runtime['components']['schemas'][name]) == constraints(doc['components']['schemas'][name]), 'Runtime Toby schema drift: '+name
    for name in ('IncidentSummary','Incident','IncidentSummaryPage','IncidentDetail','Evidence','Feedback','FeedbackRequest',
                 'IncidentBin','IncidentHistogram','IncidentClassificationCounts'):
        assert constraints(runtime['components']['schemas'][name]) == constraints(doc['components']['schemas'][name]), 'Runtime incident schema drift: '+name
    for name in ('Timeline','TimelineBin','TimelineOverview'):
        assert constraints(runtime['components']['schemas'][name]) == constraints(doc['components']['schemas'][name]), 'Runtime timeline schema drift: '+name
    for path in ('/jobs', '/jobs/{job_id}/executions', '/jobs/{job_id}/executions/{execution_id}', '/jobs/{job_id}/summary', '/jobs/{job_id}/timeline', '/jobs/{job_id}/timeline/overview', '/jobs/{job_id}/incidents', '/jobs/{job_id}/incidents/{incident_id}'):
        actual = runtime['paths']['/api'+path]['get']
        expected = doc['paths'][path]['get']
        assert actual['responses']['200']['content']['application/json']['schema'] == expected['responses']['200']['content']['application/json']['schema']
        assert {p['name'] for p in actual['parameters']} == {p['name'] for p in expected['parameters']}
    for path, method in (('/jobs','get'),('/jobs/{job_id}','delete')):
        actual = runtime['paths']['/api'+path][method]
        expected = doc['paths'][path][method]
        assert set(actual['responses']) == set(expected['responses']), 'Runtime history status drift: ' + path
        assert {p['name'] for p in actual['parameters']} == {p['name'] for p in expected['parameters']}
        if method == 'delete':
            assert 'content' not in actual['responses']['204'], 'Delete must have an empty response'
    for path,method in (('/jobs/{job_id}/incidents/{incident_id}/analyses','get'),('/jobs/{job_id}/incidents/{incident_id}/analyses','post'),('/jobs/{job_id}/analyses/{analysis_id}','get'),('/jobs/{job_id}/analyses/{analysis_id}/cancel','post')):
        actual=runtime['paths']['/api'+path][method];expected=doc['paths'][path][method]
        assert set(actual['responses'])==set(expected['responses']), 'Runtime analysis status drift: '+path
        assert {p['name'] for p in actual['parameters']}=={p['name'] for p in expected['parameters']}
        for code in ('200','202'):
            if code in actual['responses']:
                assert actual['responses'][code]['content']['application/json']['schema']==expected['responses'][code]['content']['application/json']['schema']
                if code=='202': assert constraints(actual['responses'][code]['headers'])==constraints(expected['responses'][code]['headers'])
    for path in ('/jobs/{job_id}/event', '/jobs/{job_id}/source'):
        actual = runtime['paths']['/api'+path]['get']
        expected = doc['paths'][path]['get']
        assert actual['responses']['200']['content']['application/json']['schema'] == expected['responses']['200']['content']['application/json']['schema'], 'Runtime evidence response drift'
        assert {p['name'] for p in actual['parameters']} == {p['name'] for p in expected['parameters']}, 'Runtime evidence query drift'
        for name in ('before','after'):
            if path.endswith('/source'):
                query = next(p for p in actual['parameters'] if p['name']==name)['schema']
                declared_query = next(p for p in expected['parameters'] if p['name']==name)['schema']
                assert constraints(query)==constraints(declared_query), 'Runtime evidence context drift'
    path='/jobs/{job_id}/incidents/{incident_id}/feedback'
    feedback_actual=runtime['paths']['/api'+path]['post']
    feedback_expected=doc['paths'][path]['post']
    assert set(feedback_actual['responses'])==set(feedback_expected['responses']), 'Runtime feedback status drift'
    assert constraints(feedback_actual['responses']['201']['headers'])==constraints(feedback_expected['responses']['201']['headers'])
    assert feedback_actual['responses']['201']['content']['application/json']['schema']==feedback_expected['responses']['201']['content']['application/json']['schema']
    assert feedback_actual['requestBody']['content']['application/json']['schema']==feedback_expected['requestBody']['content']['application/json']['schema']
    assert {p['name'] for p in feedback_actual['parameters']}=={p['name'] for p in feedback_expected['parameters']}
    for path,method,code in (('/jobs','post','202'),('/jobs/{job_id}','get','200'),('/jobs/{job_id}/cancel','post','202'),('/jobs/{job_id}/files','get','200')):
        actual=runtime['paths']['/api'+path][method]['responses'][code]
        expected=doc['paths'][path][method]['responses'][code]
        assert actual['content']['application/json']['schema']==expected['content']['application/json']['schema'], 'Runtime job response drift'
        if code=='202' and path=='/jobs':
            assert actual['headers']==expected['headers'], 'Runtime job Location drift'
    for path, method, code in (('/profiles','post','201'),('/profiles/detail','get','200'),('/profiles/draft','put','200'),('/profiles/validate','post','200'),('/profiles/approve','post','200'),('/profiles/proposals','post','201')):
        actual = runtime['paths']['/api'+path][method]
        expected = doc['paths'][path][method]
        assert actual['responses'][code]['headers'] == expected['responses'][code]['headers'], 'Runtime profile response headers drift: '+path
        assert actual['responses'][code]['content']['application/json']['schema'] == expected['responses'][code]['content']['application/json']['schema']
        if path in ('/profiles/draft','/profiles/validate','/profiles/approve'):
            header = next(p for p in actual['parameters'] if p['name']=='If-Match')
            assert header['in']=='header' and header['required'], 'Runtime profile If-Match contract drift'
    deletion = runtime['paths']['/api/profiles/detail']['delete']
    assert set(deletion['responses']) == set(doc['paths']['/profiles/detail']['delete']['responses']), 'Runtime profile delete status drift'
    assert next(p for p in deletion['parameters'] if p['name']=='If-Match')['required'], 'Runtime profile If-Match contract drift'
    for path, method in (('/modules/check','post'), ('/modules/path-template','post'), ('/modules/pm-candidates','post'), ('/modules/discover','post'), ('/modules/dates','get'), ('/modules/files','get')):
        expected = doc['paths'][path][method]
        actual = runtime['paths']['/api'+path][method]
        assert {p['name'] for p in actual.get('parameters',[])} == {p['name'] for p in expected['parameters']}, 'Runtime catalog query drift: '+path
        for p in actual.get('parameters',[]):
            if p['name'] == 'limit':
                assert p['schema']['default'] == 100 and p['schema']['minimum'] == 1 and p['schema']['maximum'] == 500
            if path == '/modules/files' and p['name'] == 'source':
                declared = next(value for value in expected['parameters'] if value['name'] == 'source')
                assert all(p['schema'].get(key) == declared['schema'].get(key)
                           for key in ('type', 'enum', 'default')), 'Runtime catalog source drift'
        assert actual['responses']['200']['content']['application/json']['schema'] == expected['responses']['200']['content']['application/json']['schema']
    discovery = runtime['paths']['/api/modules/discover']['post']
    declared_discovery = doc['paths']['/modules/discover']['post']
    assert discovery['requestBody']['content']['application/json']['schema'] == declared_discovery['requestBody']['content']['application/json']['schema']
    assert set(discovery['responses']) == set(declared_discovery['responses']), 'Discovery status drift'
    for name in ('ModuleDiscoveryRequest', 'ModuleDiscoveryResult', 'DiscoveredModule'):
        assert constraints(runtime['components']['schemas'][name]) == constraints(doc['components']['schemas'][name]), 'Discovery schema drift: '+name
    for method in ('get', 'put'):
        response = runtime['paths']['/api/settings'][method]['responses']['200']
        assert response['content']['application/json']['schema']['$ref'] == '#/components/schemas/Settings'
        assert response['headers']['ETag']['schema']['type'] == 'string'
    header = next(p for p in runtime['paths']['/api/settings']['put']['parameters'] if p['name'] == 'If-Match')
    assert header['in'] == 'header' and header['required'], 'Runtime settings If-Match contract drift'

def validate_semantics(value):
    """Cross-field fixture checks; does not replace service/Repository validation."""
    if isinstance(value,list):
        for child in value:
            validate_semantics(child)
        return
    if not isinstance(value,dict):
        return
    if {'name','version','samples'} <= value.keys() and isinstance(value['samples'],dict) and 'files' in value['samples']:
        from api.proposal_models import ProfileProposalRequest
        ProfileProposalRequest.model_validate(value)
    if value.get('mode')=='manual' and {'lower','upper'}<=value.keys():
        assert value['lower']<value['upper'], 'manual lower must be less than upper'
    if {'profile_version','module_id','recipe','process_type','samples','items'}<=value.keys():
        identities=[(row['job_id'],row['execution_id']) for row in value['samples']]
        assert len(identities)==len(set(identities)), 'duplicate training process'
        assert any(row['included'] for row in value['samples']), 'at least one included sample required'
        keys=[(row['key'],row['occurrence']) for row in value['items']]
        assert len(keys)==len(set(keys)), 'duplicate baseline item'
    if {'analysis_id','purpose','status','response'}<=value.keys() and value.get('response'):
        response=value['response']
        allowed={(row['job_id'],row['event_id']) for row in response['evidence']}
        assert len(allowed)==len(response['evidence']), 'duplicate citation key'
        groups=[row['evidence_refs'] for field in ('observed_facts','suspected_points') for row in response[field]]
        groups.append(response['selection_evidence_refs'])
        for group in groups:
            assert all((row['job_id'],row['event_id']) in allowed for row in group), 'claim cites missing evidence'
    if {'modules','alarm_roots','default_module_id'}<=value.keys():
        ids=[row['module_id'] for row in value['modules']]
        assert len(ids)==len(set(ids)), 'duplicate module_id'
        assert value['default_module_id'] is None or value['default_module_id'] in ids, 'unknown default module'
        names={}
        for row in value['modules']:
            names.setdefault(row['equipment_id'],[]).extend([row['pm'],*row['aliases']])
        assert all(len(used)==len(set(used)) for used in names.values()), 'duplicate PM or alias in one equipment'
        assert set(value['alarm_roots'])<=set(names), 'alarm root for unknown equipment'
    if 'target_date' in value:
        from datetime import datetime
        datetime.strptime(value['target_date'],'%Y%m%d')
    for child in value.values():
        validate_semantics(child)

def check_examples(doc, operations):
    samples = load(TARGET / 'EXAMPLES.json')
    for case in samples['valid']:
        if case['part'] == 'data_model':
            model = next(model for model in DATA_MODELS if model.__name__ == case['schema'])
            validator({'$ref': '#/components/schemas/' + case['schema']}, doc).validate(case['body'])
            model.model_validate(case['body'])
            continue
        operation = operations[case['operation_id']]
        if case['part'] == 'request':
            media = operation['requestBody']['content']['application/json']
        else:
            media = operation['responses'][case['status']]['content']['application/json']
        validator(media['schema'], doc).validate(case['body'])
        validate_data_nested(case['body'])
        validate_semantics(case['body'])
    for case in samples['invalid']:
        if case['kind'] == 'data_model':
            assert case['schema'] == 'ParsedEvent'
            try:
                ParsedEvent.model_validate(case['body'])
            except ValidationError:
                pass
            else:
                raise AssertionError('Invalid DATA example accepted: '+case['name'])
        elif case['kind']=='semantic':
            validator({'$ref':'#/components/schemas/'+case['schema']},doc).validate(case['body'])
            try:
                validate_semantics(case['body'])
            except (AssertionError, ValueError):
                pass
            else:
                raise AssertionError('Invalid semantic example accepted: '+case['name'])
        else:
            errors = list(validator({'$ref':'#/components/schemas/'+case['schema']},doc).iter_errors(case['body']))
            assert errors, 'Invalid schema example accepted: '+case['name']
    count = 0
    for operation in operations.values():
        containers = [operation.get('requestBody', {})] + list(operation['responses'].values())
        for container in containers:
            media = container.get('content',{}).get('application/json',{})
            if 'example' in media:
                validator(media['schema'],doc).validate(media['example'])
                validate_data_nested(media['example'])
                validate_semantics(media['example'])
                count += 1
    return len(samples['valid']), len(samples['invalid']), count

def check_links():
    for path in [ROOT/'README.md', ROOT/'docs/PROJECT_SPEC.md', ROOT/'docs/architecture/README.md', *TARGET.glob('*.md')]:
        for link in re.findall(r'\]\(([^)]+)\)', path.read_text(encoding='utf-8')):
            if re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:',link) or link.startswith('#'):
                continue
            filename = link.split('#')[0]
            assert (path.parent / filename).exists(), f'Broken link: {path}: {link}'

def render(doc):
    paths = doc['paths']
    base_path = urlsplit(doc['servers'][0]['url']).path.rstrip('/')
    def shape(schema):
        if '$ref' in schema:
            return schema['$ref'].split('/')[-1]
        if 'allOf' in schema:
            return ' & '.join(shape(x) for x in schema['allOf'])
        if 'anyOf' in schema:
            return ' / '.join(shape(x) for x in schema['anyOf'])
        if schema.get('type') == 'array':
            return shape(schema['items'])+'[]'
        return str(schema.get('type','object'))
    operations = [operation for methods in paths.values() for operation in methods.values()]
    implemented = sum(operation['x-implementation'] == 'implemented' for operation in operations)
    lines=['# SHERLOG API 상세 목록', '', '> API_CONTRACT.json에서 생성한 조회용 문서. 각 경로의 구현 상태를 확인한다. planned는 미구현 계약안이다.',
           '', f'계약 {len(operations)}개 동작 중 구현 {implemented}개·계획 {len(operations) - implemented}개. 구현 표시는 실제 라우트와 대조하며 전체 분석·AI 실호출·목표 PC 검증 완료를 뜻하지 않는다.',
           '', '범위·오류·상태 정책은 [API_SPEC.md](API_SPEC.md), 타입·필수/선택·기본값은 [API_CONTRACT.json](API_CONTRACT.json)이 기준이다.', '']
    for path, methods in paths.items():
        for method, operation in methods.items():
            lines += [f'## `{operation["operationId"]}` — {operation["summary"]}', '', f'`{method.upper()} {base_path}{path}`', '',
                      f'구현: {operation["x-implementation"]} · 단계: {operation["x-phase"]} · 담당: {operation["x-owner"]} · 화면: {", ".join(operation["x-screens"]) or "공통"} · 요구사항: {", ".join(operation["x-requirements"]) or "실행 기반"}', '', operation['description'], '']
            if operation['parameters']:
                lines += ['| 위치 | 필드 | 타입 | 필수 | 설명 |','| --- | --- | --- | --- | --- |']
                for p in operation['parameters']:
                    detail=p.get('description') or p['schema'].get('description','')
                    if 'default' in p['schema']:
                        detail += ' 기본값: '+str(p['schema']['default'])
                    lines.append(f'| {p["in"]} | `{p["name"]}` | {shape(p["schema"])} | {"예" if p["required"] else "아니오"} | {detail} |')
                lines += ['']
            if 'requestBody' in operation:
                body_schema=operation['requestBody']['content']['application/json']['schema']['$ref'].split('/')[-1]
                lines += [f'요청 JSON: `{body_schema}` (아래 DTO 필드표 참조).', '']
            results=[]
            for code,result in operation['responses'].items():
                if code.startswith('2'):
                    body_name=result.get('content',{}).get('application/json',{}).get('schema',{}).get('$ref','본문 없음').split('/')[-1]
                    results.append(f'`{code}` {body_name}')
            lines += ['성공: '+', '.join(results)+'. 오류: '+', '.join('`'+k+'`' for k in operation['responses'] if not k.startswith('2'))+'.', '']
            if 'requestBody' in operation and 'example' in operation['requestBody']['content']['application/json']:
                lines += ['요청 예시:', '', '```json', json.dumps(operation['requestBody']['content']['application/json']['example'],ensure_ascii=False,indent=2), '```','']

    lines += ['## DTO 필드', '', 'JSON 객체의 미지정 키는 기본적으로 거부한다. `additionalProperties`를 허용한 metrics/검증/생성 정보만 확장된다.',
              'DATA에서 추출한 타입은 현재 Pydantic 모델과 일치한다. 스키마가 표현하지 못하는 모델 검증·참조 제약은 API_SPEC.md와 DATA 코드를 함께 따른다.', '']
    for name,schema in doc['components']['schemas'].items():
        if schema.get('type') != 'object' or not schema.get('properties'):
            continue
        lines += [f'### `{name}`', '', '| 필드 | 타입 | 필수 | 설명/기본값 |', '| --- | --- | --- | --- |']
        for field,s in schema['properties'].items():
            detail=s.get('description','')
            if 'enum' in s:
                detail += ' 값: '+', '.join(map(str,s['enum']))
            if 'default' in s:
                detail += ' 기본값: '+json.dumps(s['default'],ensure_ascii=False)
            if not detail:
                detail = '이름대로의 값. 중첩 타입은 해당 DTO 참조.'
            lines.append(f'| `{field}` | {shape(s)} | {"예" if field in schema.get("required",[]) else "아니오"} | {detail.replace(chr(10), " ").replace("|", "/")} |')
        lines += ['']
    return '\n'.join(lines)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--render', action='store_true', help='Regenerate ENDPOINTS.md from API_CONTRACT.json')
    args=parser.parse_args()
    doc=load(TARGET / 'API_CONTRACT.json')
    validate(doc)
    check_refs(doc, doc)
    operations={}
    for path, methods in doc['paths'].items():
        for method, operation in methods.items():
            oid=operation['operationId']
            assert oid not in operations, 'Duplicate operationId: '+oid
            operations[oid]=operation
            assert operation['x-implementation'] in ('planned', 'implemented')
            assert operation['x-owner'] and operation['x-phase'] in ('P0','P1')
            assert set(operation['x-requirements']) <= {'FR-'+str(n).zfill(2) for n in range(1,23)}
            assert operation['responses']
    assert doc['security'] == [{'LocalSession':[]}]
    check_data_schemas(doc)
    check_runtime_routes(doc)
    check_sql_enums(doc)
    positives, negatives, inline=check_examples(doc,operations)
    rendered=render(doc)
    if args.render:
        (TARGET / 'ENDPOINTS.md').write_text(rendered,encoding='utf-8',newline='\n')
    else:
        assert (TARGET / 'ENDPOINTS.md').read_text(encoding='utf-8') == rendered, 'Run --render after changing the contract'
    check_links()
    print(f'PASS: OpenAPI 3.1, {len(operations)} operations, all local refs, 8 DATA models/nested schemas, SQLite status/purpose/pairing enums')
    print(f'PASS: {positives} positive / {negatives} negative / {inline} inline examples; nested DATA validation; Markdown links; generated endpoint document')
    print('Contract validation only. No HTTP server, user DB or equipment logs were used.')

if __name__ == '__main__':
    main()
