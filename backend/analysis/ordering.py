"""여러 파일 이벤트의 시각 비교·순서와 시간 역전(docs/requirements/DOMAIN_DECISIONS.md 3장 D01).

두 순서를 섞지 않는다.
- 타임라인 순서: (시각, file_id, byte_offset, event_id), 시각 미상은 뒤의 별도 구간.
  DB 조회 규칙(docs/architecture/QUERY_RULES.md 1장)과 같은 순서다.
- 복원 순서: 같은 로그 흐름의 원문 기록 순서. Run–End 짝·계층 복원은 이 순서를 쓰고,
  시각이 거꾸로 가도 순서를 바꾸지 않고 역전만 남긴다.
원문 ts·byte_offset·event_id는 바꾸지 않는다. 비교할 때만 정수 마이크로초로 해석한다.
"""

import re
from datetime import datetime, timedelta
from pathlib import PurePosixPath
from typing import Iterable, Iterator, List, NamedTuple, Optional, Tuple

from parsing.engine import FILE_ONLY_GROUPS, match_file
from parsing.models import TS_PATTERN, LogFile, ParsedEvent
from parsing.profile import ParsingProfile

_EPOCH = datetime(1, 1, 1)  # 정수 마이크로초의 기준점. 로그 시각에 시간대를 붙이지 않는다
_MICRO = timedelta(microseconds=1)


def ts_micros(ts: Optional[str]) -> Optional[int]:
    """DATA ts를 비교용 정수 마이크로초로. `.5`와 `.500000`은 같다. 없거나 형식이 틀리면 None(시각 미상)."""
    if ts is None or not re.fullmatch(TS_PATTERN, ts):
        return None
    try:
        return (datetime.fromisoformat(ts) - _EPOCH) // _MICRO
    except ValueError:  # 2월 30일처럼 모양은 맞지만 없는 날짜
        return None


def timeline_key(ts: Optional[str], file_id: str, byte_offset: int, event_id: str) -> Tuple:
    """타임라인 정렬 키. 시각 미상은 시각 있는 이벤트 뒤에 원문 위치 순으로 온다."""
    micros = ts_micros(ts)
    return (micros is None, micros or 0, file_id, byte_offset, event_id)


def elapsed_us(start_ts: Optional[str], end_ts: Optional[str]) -> Tuple[Optional[int], Optional[str]]:
    """두 원문 시각의 차이(마이크로초)와 값이 없을 때의 이유. 음수를 0초·절댓값으로 바꾸지 않는다."""
    start, end = ts_micros(start_ts), ts_micros(end_ts)
    if start is None or end is None:
        return None, "unknown_time"
    if end < start:
        return None, "negative_duration"
    return end - start, None


class StreamFile(NamedTuple):
    """복원 순서를 정할 파일 하나. file_id는 작업 내 파일 ID(log_file.file_id)다."""

    file_id: str
    stream: Tuple  # 같은 로그 흐름이면 같은 값
    date: str  # YYYYMMDD
    hour: Optional[int]  # 날짜별 파일(알람)은 None


def stream_file(file_id: str, log_file: LogFile, profile: ParsingProfile) -> StreamFile:
    """로그 흐름 = source_root·log_type과, 파일 이름 그룹 중 date·hour를 뺀 값(예: submodule)이 같은 파일들.

    이 그룹은 승인 프로파일의 파일 이름 규칙이 정한다(docs/architecture/DATA_HANDOFF.md 3장).
    """
    log_type = next((t for t in profile.log_types if t.log_type == log_file.log_type), None)
    if log_type is None:
        raise ValueError(f"프로파일에 없는 log_type이다: {log_file.source_file}")
    groups = match_file(log_type, PurePosixPath(log_file.source_file).name) or {}
    named = tuple(sorted((k, v) for k, v in groups.items() if k not in FILE_ONLY_GROUPS))
    return StreamFile(file_id, (log_file.source_root, log_file.log_type, named), log_file.date, log_file.hour)


def _start(f: StreamFile) -> datetime:
    return datetime.strptime(f.date, "%Y%m%d") + timedelta(hours=f.hour or 0)


def segments(files: Iterable[StreamFile]) -> List[List[StreamFile]]:
    """같은 흐름의 파일을 시간순으로 잇는다. 바로 다음 시간(날짜별 파일은 다음 날) 파일이 아니면 끊는다.

    빠진 시간에 기록이 없었는지 파일을 잃었는지는 로그로 알 수 없으므로 연속을 증명하지 못한 곳은 잇지 않는다.
    읽기에 실패한 파일을 빼고 넘기면 같은 이유로 그 자리에서 끊긴다. 한 구간 안의 복원 순서는
    구간의 파일 순서대로 각 파일 이벤트를 byte_offset 순으로 이어 읽은 것이다.
    """
    result: List[List[StreamFile]] = []
    for f in sorted(files, key=lambda f: (f.stream, _start(f), f.file_id)):
        last = result[-1][-1] if result else None
        step = timedelta(hours=1) if f.hour is not None else timedelta(days=1)
        if last is not None and last.stream == f.stream and _start(last) + step == _start(f):
            result[-1].append(f)
        else:
            result.append([f])
    return result


class Inversion(NamedTuple):
    """원문 순서에서 직전 줄보다 이른 시각이 나온 곳. 양쪽 근거를 함께 남긴다."""

    event_id: str
    previous_event_id: str
    back_us: int  # 직전 줄보다 이른 정도. 양수


def inversions(events: Iterable[ParsedEvent]) -> Iterator[Inversion]:
    """복원 순서로 받은 한 구간의 이벤트에서 시간 역전을 찾는다. 순서는 바꾸지 않는다.

    직전의 시각 있는 줄과만 비교한다. 시계가 한 번 뒤로 가면 그 줄 하나만 나오고 뒤따르는 정상 진행은 나오지 않는다.
    """
    previous: Optional[Tuple[str, int]] = None
    for event in events:
        micros = ts_micros(event.ts)
        if micros is None:
            continue
        if previous is not None and micros < previous[1]:
            yield Inversion(event.event_id, previous[0], previous[1] - micros)
        previous = (event.event_id, micros)
