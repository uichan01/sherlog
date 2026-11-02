"""Append-only dictionary snapshots; never update analysis or AI rows."""
import threading

from api.catalog_paging import CatalogPaging, digest, stale
from api.dictionary_models import ErrorDictionaryPage, ErrorDictionaryRecord
from api.errors import ApiError
from parsing.error_dictionary import ErrorDictionary
from storage import encode_json


def record(row):
    if row is None:
        raise ApiError(404, 'RESOURCE_NOT_FOUND', '에러 사전을 찾을 수 없습니다.')
    try:
        dictionary = ErrorDictionary.model_validate_json(row['dictionary_json'], strict=True)
        if dictionary.version_id != row['dictionary_version']:
            raise ValueError('version mismatch')
        return ErrorDictionaryRecord(dictionary_version=row['dictionary_version'], dictionary=dictionary)
    except ValueError:
        raise ApiError(500, 'DICTIONARY_DATA_INVALID', '저장된 에러 사전 형식을 확인하세요.') from None


class ErrorDictionaryService:
    def __init__(self, database):
        self.database = database
        self.paging = CatalogPaging()
        self.guard = threading.RLock()

    def get(self, version):
        with self.database.reader() as unit:
            return record(unit.fetchone('SELECT * FROM error_dictionary WHERE dictionary_version=?', (version,)))

    async def create(self, dictionary):
        # Revalidate even for internal callers; do not trust model_construct().
        raw = dictionary.model_dump(mode='json', exclude_unset=True)
        value = ErrorDictionary.model_validate(raw, strict=True)
        payload = encode_json(raw)
        def save(unit):
            if unit.scalar('SELECT count(*) FROM error_dictionary WHERE dictionary_version=?', (value.version_id,)):
                raise ApiError(409, 'RESOURCE_IN_USE', '같은 에러 사전 버전이 이미 등록되어 있습니다. 새 버전을 사용하세요.')
            unit.execute('INSERT INTO error_dictionary(dictionary_version,dictionary_json) VALUES (?,?)',
                         (value.version_id, payload))
            return record(unit.fetchone('SELECT * FROM error_dictionary WHERE dictionary_version=?', (value.version_id,)))
        return await self.database.awrite(save)

    def listing(self, status, limit, cursor):
        with self.guard:
            binding = digest({'endpoint': 'error-dictionaries', 'status': status, 'limit': limit})
            snapshot, offset = None, 0
            if cursor is not None:
                sid, offset, snapshot = self.paging.resolve(cursor, binding, limit)
            with self.database.reader() as unit:
                with unit.query_budget(2):
                    items = unit.fetchall("SELECT dictionary_version,json_extract(dictionary_json,'$.name') AS name,"
                        "json_extract(dictionary_json,'$.version') AS version,json_extract(dictionary_json,'$.status') AS status "
                        "FROM error_dictionary WHERE (? IS NULL OR json_extract(dictionary_json,'$.status')=?) "
                        "ORDER BY name COLLATE BINARY,version,dictionary_version COLLATE BINARY", (status, status))
            signature = digest(items)
            if snapshot is None:
                sid = self.paging.create(binding, 'error-dictionaries', signature, items)
            elif snapshot.signature != signature:
                stale()
            values, page = self.paging.page(sid, offset, limit)
            return ErrorDictionaryPage(items=values, page=page)

    def close(self):
        with self.guard:
            self.paging.close()
