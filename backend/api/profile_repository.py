"""Store DATA profile JSON once; edits and ETag checks share one writer unit."""
import json

from pydantic import ValidationError

from api.catalog_paging import digest
from api.errors import ApiError
from api.profile_models import ProfileRecord, ProfileValidation
from parsing.profile import ParsingProfile
from storage import encode_json

# -310/-348: the app's built-in profile is the approved '기본' carrying this note; rows from -310 have it too, so no row is
# rewritten to mark it. shortcut: a user profile copying name and note counts as built-in; add a stored flag if that happens.
BUILTIN_NAME = '기본'
BUILTIN_NOTE = '앱 기본 프로파일. 규칙은 backend/parsing/profiles/dummy_etch.json(v{version})이고 AI 없이 쓸 수 있다'
BUILTIN_SQL = ("json_extract(profile_json,'$.name')='" + BUILTIN_NAME + "' AND "
               "json_extract(profile_json,'$.description') LIKE '앱 기본 프로파일.%' AND json_extract(profile_json,'$.status')='approved'")

PUBLIC_GENERATION = {'model', 'prompt_version', 'sample_refs', 'samples', 'reasons', 'usage', 'attempts',
                     'aggregate_usage', 'field_validation', 'policy', 'requested_at', 'generated_at', 'selection', 'imported'}
# -555: what an imported tool report may show. It stays under generation.imported.tool_report, never in the keys the
# app's own AI generation fills (selection, samples, ...), so a tool claim cannot read as something this app checked.
TOOL_REPORT_KEYS = ('tool', 'pm', 'date', 'all_lines_parsed', 'selection', 'full_trial', 'full_trial_repairs',
                    'sample_validation', 'model', 'aggregate_usage')


def imported_generation(report, imported_at):
    return {'imported': {'from': 'win7_profile_tool', 'imported_at': imported_at,
                         # private keys never reach the DB, not only the API response
                         'tool_report': public_metadata({key: report[key] for key in TOOL_REPORT_KEYS if key in (report or {})})}}
PRIVATE_KEYS = {'key', 'api_key', 'access_token', 'token', 'authorization', 'password', 'secret',
                'prompt', 'raw_prompt', 'request', 'response', 'raw_response'}


def public_metadata(value):
    if isinstance(value, dict):
        return {key: public_metadata(child) for key, child in value.items() if key.lower() not in PRIVATE_KEYS}
    if isinstance(value, list):
        return [public_metadata(child) for child in value]
    return value


def record_tag(row):
    return '"' + digest({key: json.loads(row[key]) for key in ('profile_json', 'validation_json', 'generation_json')}) + '"'


def precondition(row, expected):
    if expected is None:
        raise ApiError(428, 'IF_MATCH_REQUIRED', '최신 프로파일의 ETag가 필요합니다.')
    if expected != record_tag(row):
        raise ApiError(412, 'EDIT_CONFLICT', '프로파일이 변경되었습니다. 최신 버전을 다시 읽으세요.')


def rules_digest(profile):
    return digest(profile.model_dump(mode='json', exclude={'status'}))


def load_profile(row):
    try:
        return ParsingProfile.model_validate_json(row['profile_json'], strict=True)
    except (ValueError, ValidationError):
        raise ApiError(500, 'PROFILE_DATA_INVALID', '저장된 프로파일 형식을 확인하세요.') from None


def public_record(row):
    try:
        profile = load_profile(row)
        saved = json.loads(row['validation_json'])
        validation = None if not saved else ProfileValidation.model_validate(
            {key:saved[key] for key in ProfileValidation.model_fields if key in saved})
        generation = json.loads(row['generation_json'])
        generation = public_metadata({key:value for key,value in generation.items() if key in PUBLIC_GENERATION})
        return ProfileRecord(profile_version=row['profile_version'], profile=profile, validation=validation, generation=generation)
    except (ValueError, KeyError, TypeError):
        raise ApiError(500, 'PROFILE_DATA_INVALID', '저장된 프로파일 근거 형식을 확인하세요.') from None


def row_for(unit, version):
    row = unit.fetchone('SELECT profile_version,profile_json,validation_json,generation_json FROM parsing_profile WHERE profile_version=?', (version,))
    if row is None:
        raise ApiError(404, 'RESOURCE_NOT_FOUND', '프로파일을 찾을 수 없습니다.')
    return row


class ProfileRepository:
    def __init__(self, database):
        self.database = database

    def get(self, version):
        with self.database.reader() as reader:
            return row_for(reader, version)

    async def create(self, profile, generation=None):
        return await self.database.awrite(lambda unit: self.insert(unit, profile, generation))

    def insert(self, unit, profile, generation=None):
        if unit.scalar('SELECT count(*) FROM parsing_profile WHERE profile_version=?', (profile.version_id,)):
            raise ApiError(409, 'RESOURCE_IN_USE', '같은 프로파일 버전이 이미 등록되어 있습니다.')
        unit.execute('INSERT INTO parsing_profile(profile_version,profile_json,generation_json) VALUES (?,?,?)',
                     (profile.version_id, encode_json(profile.model_dump(mode='json')), encode_json(generation or {})))
        return row_for(unit, profile.version_id)

    async def replace(self, version, profile, expected):
        def save(unit):
            old = row_for(unit, version)
            precondition(old, expected)
            previous = load_profile(old)
            if previous.status == 'approved':
                raise ApiError(409, 'RESOURCE_IN_USE', '승인한 프로파일은 새 버전으로 등록하세요.')
            if (profile.name,profile.version,profile.source) != (previous.name,previous.version,previous.source):
                raise ApiError(409, 'RESOURCE_IN_USE', '프로파일 이름·버전·출처는 변경할 수 없습니다.')
            unit.execute("UPDATE parsing_profile SET profile_json=?,validation_json='{}' WHERE profile_version=?",
                         (encode_json(profile.model_dump(mode='json')),version))
            return row_for(unit, version)
        return await self.database.awrite(save)

    def summaries(self, status):
        with self.database.reader() as reader:
            rows = reader.fetchall("SELECT p.profile_version,json_extract(profile_json,'$.name') AS name,"
                "json_extract(profile_json,'$.version') AS version,json_extract(profile_json,'$.status') AS status,"
                "json_extract(profile_json,'$.source') AS source,"
                "(SELECT json_group_array(json_extract(t.value,'$.log_type')) FROM json_each(p.profile_json,'$.log_types') t) AS log_types,"
                "json_extract(validation_json,'$.report.can_proceed') AS can_proceed,(" + BUILTIN_SQL + ") AS builtin FROM parsing_profile p "
                "WHERE (? IS NULL OR json_extract(profile_json,'$.status')=?) "
                "ORDER BY name COLLATE BINARY,version,profile_version COLLATE BINARY", (status,status), json_columns={'log_types':list})
        latest = max((row['version'] for row in rows if row['builtin']), default=None)
        for row in rows:
            row['can_proceed'] = None if row['can_proceed'] is None else bool(row['can_proceed'])
            row['builtin'] = ('latest' if row['version'] == latest else 'previous') if row['builtin'] else None
        return rows
