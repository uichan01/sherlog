"""Keep unpositioned source rows outside the chronological native corpus."""
import json


class TobyInputError(ValueError):
    def __init__(self, reason, *, source_file=None, line_no=None):
        self.reason = reason
        self.source_file = source_file
        self.line_no = line_no
        location = f' ({source_file}:{line_no})' if source_file is not None else ''
        super().__init__(reason + location)


def read_quality(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='input_quality'").fetchone():
        return None
    row = db.execute('SELECT payload FROM input_quality').fetchone()
    return json.loads(row[0]) if row else None


def quality_limitations(quality):
    if not quality or not quality['unpositioned_count']:
        return []
    lines = [f"시각·PM을 확인할 수 없는 로그 {quality['unpositioned_count']}줄은 시간순 탐색·정상 통계에서 제외했습니다. 원문은 보존되며 선후 관계와 사건 소속은 미확인입니다."]
    lines.extend(f"미해석 위치: {r['source_file']}:{r['line_no']} ({', '.join(r['missing_fields'])})."
                 for r in quality['samples'])
    if quality['samples_truncated']:
        lines.append('미해석 위치 목록은 일부 표본이며 전체 행은 작업의 원문 저장소에 보존됩니다.')
    return lines


def read_parsing_quality(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='parsing_quality'").fetchone():
        return None
    row = db.execute('SELECT payload FROM parsing_quality').fetchone()
    return json.loads(row[0]) if row else None
