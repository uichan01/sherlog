"""① 로그 목록과 ② 실행 색인(docs/architecture/DATA_ARCHITECTURE.md 4장).

경로 틀은 분석 설정의 모듈별 로그 경로(FR-01)나 알람 로그 경로(FR-03)다. `{날짜}` 자리에 YYYYMMDD가 들어간다.
예: `D:\\EQLog\\{날짜}\\PM1`(폴더), `D:\\SCAMS\\Alarm\\{날짜}.log`(파일).
source_file은 `{날짜}` 앞부분이 가리키는 폴더 기준 상대 경로다.
"""

import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from parsing.engine import IncrementalRead, match_file, read_incremental
from parsing.models import PROCESS_EVENTS, DaySummary, EventType, LogFile, ParsedEvent
from parsing.profile import LogTypeProfile, ParsingProfile

DATE_TOKEN = "{날짜}"


def _split(template: str) -> Tuple[str, str]:
    if DATE_TOKEN not in template:
        raise ValueError(f"경로 틀에 {DATE_TOKEN} 자리가 없다: {template}")
    prefix, suffix = template.split(DATE_TOKEN, 1)
    return prefix, suffix


def root_dir(template: str) -> Path:
    """source_file의 기준 폴더. `{날짜}` 앞부분이 폴더 이름 중간에서 끝나도 그 폴더의 부모가 된다."""
    prefix, _ = _split(template)
    return Path(prefix + "x").parent


def list_dates(template: str) -> List[str]:
    """로그가 있는 날짜(YYYYMMDD)를 오름차순으로. 폴더·파일 이름만 본다."""
    prefix, suffix = _split(template)
    base = root_dir(template)
    head = Path(prefix + "x").name[:-1]  # `{날짜}` 바로 앞, 같은 이름 안의 글자(예: "log_")
    if not base.is_dir():
        return []
    dates = set()
    for child in base.iterdir():
        date = child.name[len(head) : len(head) + 8]
        if child.name.startswith(head) and re.fullmatch(r"\d{8}", date) and Path(prefix + date + suffix).exists():
            dates.add(date)
    return sorted(dates)


def list_files(template: str, date: str, profile: ParsingProfile, source_root: str) -> List[LogFile]:
    """그날의 로그 파일 목록. 파일 내용은 읽지 않는다."""
    prefix, suffix = _split(template)
    day = Path(prefix + date + suffix)
    if day.is_file():  # 알람처럼 날짜마다 파일 하나
        paths = [day]
    elif day.is_dir():
        paths = sorted(p for p in day.iterdir() if p.is_file())
    else:
        paths = []
    base = root_dir(template)
    files = []
    for path in paths:
        stat = path.stat()
        log_type, groups, is_process = _classify(profile, path.name)
        files.append(
            LogFile(
                source_root=source_root,
                source_file=path.relative_to(base).as_posix(),
                date=date,
                hour=int(groups["hour"]) if "hour" in groups else None,
                log_type=log_type,
                is_process_file=is_process,
                size=stat.st_size,
                mtime=stat.st_mtime,
            )
        )
    return files


def index_processes(
    template: str,
    files: List[LogFile],
    profile: ParsingProfile,
    pm: Optional[str] = None,
    pm_aliases: Optional[Dict[str, str]] = None,
) -> List[IncrementalRead]:
    """② 공정 파일만 ③과 같은 방법으로 처음부터 읽는다. 다른 PM 경로에도 이 파일만 읽는다.

    공정 파일마다 하나씩 돌려준다. events에는 공정 이벤트만 남기고, stats·state는 파일 전체 줄의 값이다
    (BE가 log_file에 ③과 똑같이 저장한다). 시각 순 정렬은 BE가 한다.
    """
    by_type = {t.log_type: t for t in profile.log_types}
    base = root_dir(template)
    reads: List[IncrementalRead] = []
    for f in files:
        if not f.is_process_file:
            continue
        read = read_incremental(
            base / f.source_file,
            f,
            log_profile=by_type[f.log_type],
            profile_version=profile.version_id,
            pm=pm,
            pm_aliases=pm_aliases,
        )
        reads.append(read._replace(events=[e for e in read.events if e.event_type in PROCESS_EVENTS]))
    return reads


def summarize_day(date: str, files: List[LogFile], process_events: List[ParsedEvent]) -> DaySummary:
    times = [e.ts for e in process_events if e.ts]
    recipes = {e.attrs["recipe"] for e in process_events if e.event_type is EventType.PROCESS_RUN and "recipe" in e.attrs}
    return DaySummary(
        date=date,
        file_count=len(files),
        first_ts=min(times, default=None),
        last_ts=max(times, default=None),
        recipes=sorted(recipes),
    )


def _classify(profile: ParsingProfile, file_name: str) -> Tuple[Optional[str], Dict[str, str], bool]:
    for log_type in profile.log_types:
        groups = match_file(log_type, file_name)
        if groups is not None:
            return log_type.log_type, groups, _is_process_file(log_type, file_name)
    return None, {}, False


def _is_process_file(log_type: LogTypeProfile, file_name: str) -> bool:
    return any(re.match(p, file_name) for p in log_type.process_file_patterns)
