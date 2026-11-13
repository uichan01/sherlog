"""파싱 프로파일 실행 엔진. 파일 하나를 프로파일로 읽어 ParsedEvent 목록과 ParseStats를 만든다.

줄마다 독립적으로 파싱한다. 다른 줄·다른 파일을 봐야 정해지는 값(Run–End 짝, 실행 귀속,
sequence 중복 연결)은 채우지 않는다(docs/architecture/DATA_ARCHITECTURE.md 6.1장).
"""

import os
import re
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

from parsing.models import (
    PROCESS_EVENTS,
    EventType,
    FileState,
    Level,
    LevelSource,
    LogFile,
    Param,
    ParsedEvent,
    ParseStats,
    ParseStatus,
    make_event_id,
)
from parsing.error_signals import ERROR_WORDS
from parsing.profile import PARAM_GROUPS, RESERVED_GROUPS, LogTypeProfile

# 파일 이름에서만 뽑아 FileState에 쓰는 그룹. 이벤트의 attrs에는 넣지 않는다.
FILE_ONLY_GROUPS = frozenset({"hour", "date"})
NOT_ATTRS = RESERVED_GROUPS | PARAM_GROUPS | FILE_ONLY_GROUPS
# ts 그룹 바로 뒤에 남은 숫자(구분자가 있든 없든). 있으면 원문의 시각 일부를 버린 것이다. ts_format에 %f가 있어도
# ts 그룹이 소수 초 일부만 잡을 수 있어(6자리 중 3자리) 형식과 상관없이 본다(-264)
TS_TAIL = re.compile(r"[.:,]?\d")
# 한 파일에서 한 번에 읽는 상한(-260, -239에서 64MB → 8MB). 이보다 크면 이어 붙인 파일·덤프 같은 비정상 파일로 보고 읽지 않는다.
# 이벤트 메모리가 원문의 약 60배라 7.4MB 파일이면 작업자 481MB·부모 457MB를 쓴다(64MB면 각각 3.6GB 넘고 30초 제한에 걸린다).
# 멘토가 공유한 실제 가장 큰 파일(sequence 2.2MB·31,042줄)의 약 3.6배다
MAX_FILE_BYTES = 8 * 1024 * 1024
# Alarm logs commonly collect a whole day in one file; keep other kinds at 8 MiB.
MAX_ALARM_FILE_BYTES = 16 * 1024 * 1024


class FileTooLarge(ValueError):
    """MAX_FILE_BYTES보다 큰 파일. 다시 읽어도 같으므로 일시 오류가 아니다(runner가 재시도하지 않는다)."""


def check_file_size(size: int, path: Path, limit: Optional[int] = None) -> None:
    maximum = MAX_FILE_BYTES if limit is None else limit
    if size > maximum:
        raise FileTooLarge(f"{path.name}: {size:,} bytes > {maximum:,}")


def match_file(log_profile: LogTypeProfile, file_name: str) -> Optional[Dict[str, str]]:
    """파일 이름이 이 로그 종류의 규칙에 맞으면 이름에서 뽑은 그룹(hour, date, submodule 등)을 돌려준다."""
    for pattern in log_profile.file_patterns:
        found = re.match(pattern, file_name)
        if found:
            return {k: v for k, v in found.groupdict().items() if v is not None}
    return None


class IncrementalRead(NamedTuple):
    events: List[ParsedEvent]
    stats: ParseStats
    state: FileState
    reset: bool  # True면 이 파일에서 전에 낸 이벤트를 모두 버리고 events로 바꾼다


def parse_file(
    path: Path,
    *,
    source_root: str,
    source_file: str,
    log_profile: LogTypeProfile,
    profile_version: str,
    pm: Optional[str] = None,
    pm_aliases: Optional[Dict[str, str]] = None,
    max_lines: Optional[int] = None,
) -> Tuple[List[ParsedEvent], ParseStats]:
    """파일 전체(max_lines를 주면 앞에서부터 그만큼)를 읽는다. 줄바꿈 없이 끝난 마지막 줄도 온전한 줄로 본다.

    pm: 모듈 로그는 경로로 정한 PM을 넘긴다. 알람 로그처럼 줄마다 PM이 적힌 파일은 None으로 두면
        줄의 module 그룹 값(pm_aliases로 대표 이름으로 바꾼 값)이 pm이 된다.
    """
    started = time.perf_counter()
    parser = _LineParser(path.name, source_root, source_file, log_profile, profile_version, pm, pm_aliases)
    with path.open("rb") as f:
        if max_lines is None:
            limit = MAX_ALARM_FILE_BYTES if log_profile.log_type == 'alarm' else MAX_FILE_BYTES
            check_file_size(os.fstat(f.fileno()).st_size, path, limit)
            data = f.read(limit + 1)
            check_file_size(len(data), path, limit)
        else:
            # Limit the bytes actually read for a preview, not the whole file.
            # readline's bound also protects a file with no newline.
            parts, size = [], 0
            for _ in range(max_lines):
                line = f.readline(MAX_FILE_BYTES - size + 1)
                if not line:
                    break
                size += len(line)
                check_file_size(size, path)
                parts.append(line)
            data = b"".join(parts)
    events = parser.parse_chunk(data, offset=0, line_no=1, mark_incomplete_tail=False)
    return events, parser.stats(events, started)


def parse_sample_lines(rows, *, source_file: str, log_profile: LogTypeProfile,
                       profile_version: str, pm=None, pm_aliases=None) -> List[ParsedEvent]:
    """Parse already decoded, numbered sample rows with the production line parser.

    No fabricated file offsets or missing lines are exposed as real source evidence.
    Only adjacent sampled lines can continue a preceding event. This validation-only
    entry point must run in a disposable worker, just like parse_file/check_file.
    """
    parser = _LineParser(Path(source_file).name, 'sample', source_file,
                         log_profile.model_copy(update={'encodings': ['utf-8']}),
                         profile_version, pm, pm_aliases)
    events, chunk, previous = [], [], None
    for line_no, text in sorted(rows):
        if previous is not None and line_no != previous + 1:
            events.extend(chunk)
            chunk = []
        event = parser._parse_line(text.encode('utf-8'), line_no, 0, chunk, [])
        if event is not None:
            chunk.append(event)
        previous = line_no
    return events + chunk


def read_incremental(
    path: Path,
    log_file: LogFile,
    *,
    log_profile: LogTypeProfile,
    profile_version: str,
    state: Optional[FileState] = None,
    pm: Optional[str] = None,
    pm_aliases: Optional[Dict[str, str]] = None,
) -> IncrementalRead:
    """지난번 상태(state) 이후에 늘어난 부분만 읽는다(4.1장).

    - 처음 읽거나, 프로파일 버전이 바뀌었거나, 파일이 작아졌거나, 크기는 같은데 수정 시각이 바뀌었으면
      처음부터 다시 읽고 reset=True를 돌려준다.
    - 줄바꿈으로 끝나지 않은 마지막 줄(기록 중일 수 있음)은 line_incomplete 사유를 붙여 partial이나
      unparsed로 내보내고, 읽은 위치는 그 줄 앞에 둔다. 다음 호출에서 같은 event_id로 다시 나온다.
    """
    # shortcut: 파일이 커지면서 앞부분도 바뀐 경우는 알아채지 못한다. 로그는 뒤에 덧붙기만 한다고 본다.
    started = time.perf_counter()
    stat = path.stat()
    reset = (
        state is None
        or state.profile_version != profile_version
        or stat.st_size < state.size
        or (stat.st_size == state.size and stat.st_mtime != state.mtime)
    )
    parser = _LineParser(path.name, log_file.source_root, log_file.source_file, log_profile, profile_version, pm, pm_aliases)
    if not reset and stat.st_size == state.size:  # 그대로다
        return IncrementalRead([], parser.stats([], started), state, False)

    offset, line_no = (0, 1) if reset else (state.read_offset, state.line_count + 1)
    with path.open("rb") as f:
        limit = MAX_ALARM_FILE_BYTES if log_profile.log_type == 'alarm' else MAX_FILE_BYTES
        check_file_size(os.fstat(f.fileno()).st_size - offset, path, limit)  # 이어 읽을 때는 새로 읽을 부분만 본다
        f.seek(offset)
        data = f.read(limit + 1)
        check_file_size(len(data), path, limit)
        after = os.fstat(f.fileno())
    events = parser.parse_chunk(data, offset=offset, line_no=line_no, mark_incomplete_tail=True)
    complete = data.rfind(b"\n") + 1  # 마지막 줄바꿈까지의 길이
    # 크기를 잰 뒤에 줄이 더 붙었을 수 있다. 실제로 읽은 데까지를 크기로 남겨 다음 호출이 놓치지 않게 한다.
    # 수정 시각도 읽은 뒤의 값을 남긴다. 읽기 전 값이면 읽는 동안 커졌다가 멈춘 파일이 바뀐 것으로 보인다.
    seen_size = max(stat.st_size, offset + len(data))
    new_state = FileState(
        source_root=log_file.source_root,
        source_file=log_file.source_file,
        pm=pm,
        log_type=log_profile.log_type,
        date=log_file.date,
        hour=log_file.hour,
        size=seen_size,
        mtime=after.st_mtime,
        read_offset=offset + complete,
        line_count=line_no - 1 + data.count(b"\n", 0, complete),
        profile_version=profile_version,
    )
    return IncrementalRead(events, parser.stats(events, started), new_state, reset)


class _LineParser:
    """프로파일 하나로 한 파일의 줄을 읽는다. 정규식은 한 번만 컴파일한다."""

    def __init__(self, file_name, source_root, source_file, log_profile, profile_version, pm, pm_aliases):
        file_groups = match_file(log_profile, file_name) or {}
        self.defaults = {k: v for k, v in file_groups.items() if k not in FILE_ONLY_GROUPS}
        self.header_re = re.compile(log_profile.header.regex)
        ts_format = log_profile.header.ts_format
        self.check_ts_tail = bool(ts_format) and "ts" in self.header_re.groupindex
        self.rules = [(rule, re.compile(rule.regex)) for rule in log_profile.rules]
        self.aliases = pm_aliases or {}
        self.source_root, self.source_file = source_root, source_file
        self.log_profile, self.profile_version, self.pm = log_profile, profile_version, pm
        self.rule_hits: Counter = Counter()
        self.blank = 0

    def parse_chunk(self, data: bytes, *, offset: int, line_no: int, mark_incomplete_tail: bool) -> List[ParsedEvent]:
        lines = data.split(b"\n")
        incomplete_tail = lines[-1] != b""
        if not incomplete_tail:  # 마지막 줄바꿈 뒤의 빈 조각
            lines.pop()
        events: List[ParsedEvent] = []
        for i, raw in enumerate(lines):
            extra = ["line_incomplete"] if mark_incomplete_tail and incomplete_tail and i == len(lines) - 1 else []
            # shortcut: continuation은 이번에 읽은 범위 안에서만 앞 줄에 붙는다. 증분 읽기 경계를 넘지 못한다.
            event = self._parse_line(raw, line_no + i, offset, events, extra)
            if event is not None:
                events.append(event)
            offset += len(raw) + 1
        return events

    def _parse_line(self, raw, line_no, offset, events, extra) -> Optional[ParsedEvent]:
        log_profile, pm = self.log_profile, self.pm
        text, decoded = decode_line(raw.rstrip(b"\r"), log_profile.encodings)
        nul = "\0" in text
        if nul:  # 비정상 종료로 NUL이 채워진 파일. NUL이 있던 줄은 어디든 사유를 남긴다(-243)
            extra = [*extra, "nul_bytes"]
        # 앞의 UTF-8 BOM(이어 붙인 파일이면 1행이 아니어도 온다)과 NUL 채움을 떼고, 그 뒤에 이어 쓴 줄을 읽는다.
        # NUL만 있던 줄은 빈 줄로 건너뛰지 않고 실패 줄로 남긴다
        text = text.lstrip("\ufeff\0") or (text if nul else "")
        if not text.strip() and not nul:  # 문자열 속 줄바꿈이 남긴 빈 줄(10-29 멘토). 이벤트 없이 수만 센다(-231). 행 번호는 그대로
            self.blank += 1
            return None
        head = self.header_re.match(text)
        if head is None and log_profile.continuation and events and not nul:  # NUL 줄은 붙이지 않고 사유와 함께 따로 남긴다
            events[-1].message += "\n" + text
            return None

        base = {
            "event_id": make_event_id(self.source_root, self.source_file, line_no),
            "source_root": self.source_root,
            "source_file": self.source_file,
            "line_no": line_no,
            "byte_offset": offset,
            "log_type": log_profile.log_type,
            "profile_version": self.profile_version,
        }
        if head is None:
            return ParsedEvent(
                **base,
                pm=pm,
                message=text,
                parse_status=ParseStatus.UNPARSED,
                unparsed_reason=",".join(["header_mismatch" if decoded else "decode_error"] + extra),
            )

        message = text[head.end() :]
        groups = {**self.defaults, **_named(head)}
        reasons = [] if decoded else ["decode_error"]
        ts = _parse_ts(groups.get("ts"), log_profile.header.ts_format, reasons)
        if ts and self.check_ts_tail and head.start("ts") >= 0 and TS_TAIL.match(text, head.end("ts")):
            reasons.append("ts_truncated")  # 밀리초를 다른 그룹에 뺐거나 초를 버렸다. 같은 초 안의 순서가 경고 없이 사라진다
        ts_raw = {"ts_raw": groups["ts"]} if "ts_format_mismatch" in reasons else {}  # 어떤 값이 형식과 안 맞았는지 남긴다

        line_pm = groups.get("module")
        line_pm = self.aliases.get(line_pm, line_pm) if line_pm is not None else None
        matched = _first_match(self.rules, message)
        if matched is None:
            if pm is not None and line_pm is not None and line_pm != pm:
                reasons.append("pm_mismatch")
            header_fields = _named(head)
            observed_level = log_profile.level_map.get(header_fields.get(log_profile.level_group))
            return ParsedEvent(
                **base,
                pm=pm if pm is not None else line_pm,
                ts=ts,
                submodule=groups.get("submodule"),
                message=message,
                # Unknown bodies must not lose verified header metadata. These
                # fields are observations, not a guessed event type or level.
                attrs={**{k:v for k,v in groups.items() if k not in NOT_ATTRS},
                       **({"header_fields": header_fields} if header_fields else {}),
                       **({"observed_header_level": observed_level.value} if observed_level else {}), **ts_raw},
                parse_status=ParseStatus.UNPARSED,
                unparsed_reason=",".join(reasons + ["no_rule_matched"] + extra),
            )

        rule, found = matched
        self.rule_hits[rule.id] += 1
        groups.update(_named(found))

        line_pm = groups.get("module")
        line_pm = self.aliases.get(line_pm, line_pm) if line_pm is not None else None
        if pm is not None and line_pm is not None and line_pm != pm:
            reasons.append("pm_mismatch")

        level_letter = groups.get(log_profile.level_group) if log_profile.level_group else None
        if level_letter is not None and level_letter in log_profile.level_map:
            level, level_source = log_profile.level_map[level_letter], LevelSource.LOG
        else:
            if level_letter is not None:
                reasons.append("level_unmapped")
            level, level_source = rule.level or log_profile.level_default, LevelSource.RULE

        # Persist the approved header observation independently of rule shape.
        if level_source is LevelSource.LOG:
            groups['observed_header_level'] = level.value

        process_type = None
        if rule.event_type in PROCESS_EVENTS:
            process_type = log_profile.process_type_map.get(groups.get("submodule"))
            if process_type is None:
                reasons.append("process_type_unknown")

        params = _params(groups, rule.param_name, reasons)
        reasons += extra
        return ParsedEvent(
            **base,
            pm=pm if pm is not None else line_pm,
            ts=ts,
            submodule=groups.get("submodule"),
            function=groups.get("function"),
            args=groups["args"].split() if groups.get("args") else [],
            status=groups.get("status"),
            event_type=rule.event_type,
            process_type=process_type,
            level=level,
            level_source=level_source,
            message=message,
            params=params,
            attrs={**{k: v for k, v in groups.items() if k not in NOT_ATTRS}, **ts_raw},
            parse_status=ParseStatus.PARTIAL if reasons else ParseStatus.OK,
            unparsed_reason=",".join(reasons) or None,
        )

    def stats(self, events: List[ParsedEvent], started: float) -> ParseStats:
        counts = Counter(e.parse_status for e in events)
        return ParseStats(
            source_root=self.source_root,
            source_file=self.source_file,
            ok=counts[ParseStatus.OK],
            partial=counts[ParseStatus.PARTIAL],
            unparsed=counts[ParseStatus.UNPARSED],
            continued=sum(e.message.count("\n") for e in events),  # 원문 줄에는 줄바꿈이 없어 붙인 줄만 센다
            blank=self.blank,
            incomplete_errors=sum(e.parse_status is not ParseStatus.OK and bool(
                e.event_type is EventType.ERROR or ERROR_WORDS.search(e.message)
                or e.attrs.get("observed_header_level") == Level.ERROR.value) for e in events),
            unparsed_reasons=dict(Counter(r for e in events if e.unparsed_reason for r in e.unparsed_reason.split(","))),
            rule_hits=dict(self.rule_hits),
            elapsed_ms=(time.perf_counter() - started) * 1000,
        )


def decode_line(raw: bytes, encodings: List[str]) -> Tuple[str, bool]:
    """앞의 인코딩부터 시도한다. 모두 안 되면 첫 인코딩으로 깨진 글자를 바꿔 넣고 False를 돌려준다."""
    for encoding in encodings:
        try:
            return raw.decode(encoding), True
        except UnicodeDecodeError:
            pass
    return raw.decode(encodings[0], errors="replace"), False


def _first_match(rules, message: str):
    for rule, rx in rules:
        found = rx.match(message)
        if found:
            return rule, found
    return None


def _named(found: "re.Match[str]") -> Dict[str, str]:
    return {k: v for k, v in found.groupdict().items() if v is not None}


def _parse_ts(raw: Optional[str], ts_format: Optional[str], reasons: List[str]) -> Optional[str]:
    if raw is None or ts_format is None:
        return None
    try:
        return datetime.strptime(raw, ts_format).isoformat(timespec="milliseconds")
    except ValueError:
        reasons.append("ts_format_mismatch")
        return None


def _params(groups: Dict[str, str], default_name: Optional[str], reasons: List[str]) -> List[Param]:
    if "param_value" not in groups:
        return []
    name = groups.get("param_name") or default_name
    if name is None:  # 이름 그룹이 빈 값을 잡았거나 안 잡혔다. 파일 전체를 실패시키지 않고 이 줄만 표시한다(-264)
        reasons.append("param_name_empty")
        return []
    raw = groups["param_value"]
    try:
        value = float(raw)
    except ValueError:
        value = raw
    return [Param(name=name, value=value, unit=groups.get("param_unit"))]
