"""파싱 프로파일 실행 엔진. 파일 하나를 프로파일로 읽어 ParsedEvent 목록과 ParseStats를 만든다.

줄마다 독립적으로 파싱한다. 다른 줄·다른 파일을 봐야 정해지는 값(Run–End 짝, 실행 귀속,
sequence 중복 연결)은 채우지 않는다(docs/architecture/DATA_ARCHITECTURE.md 6.1장).
"""

import re
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from parsing.models import (
    PROCESS_EVENTS,
    LevelSource,
    Param,
    ParsedEvent,
    ParseStats,
    ParseStatus,
    make_event_id,
)
from parsing.profile import PARAM_GROUPS, RESERVED_GROUPS, LogTypeProfile

# 파일 이름에서만 뽑아 FileState에 쓰는 그룹. 이벤트의 attrs에는 넣지 않는다.
FILE_ONLY_GROUPS = frozenset({"hour", "date"})
NOT_ATTRS = RESERVED_GROUPS | PARAM_GROUPS | FILE_ONLY_GROUPS


def match_file(log_profile: LogTypeProfile, file_name: str) -> Optional[Dict[str, str]]:
    """파일 이름이 이 로그 종류의 규칙에 맞으면 이름에서 뽑은 그룹(hour, date, submodule 등)을 돌려준다."""
    for pattern in log_profile.file_patterns:
        found = re.match(pattern, file_name)
        if found:
            return {k: v for k, v in found.groupdict().items() if v is not None}
    return None


def parse_file(
    path: Path,
    *,
    source_root: str,
    source_file: str,
    log_profile: LogTypeProfile,
    profile_version: str,
    pm: Optional[str] = None,
    pm_aliases: Optional[Dict[str, str]] = None,
) -> Tuple[List[ParsedEvent], ParseStats]:
    """파일 전체를 읽는다.

    pm: 모듈 로그는 경로로 정한 PM을 넘긴다. 알람 로그처럼 줄마다 PM이 적힌 파일은 None으로 두면
        줄의 module 그룹 값(pm_aliases로 대표 이름으로 바꾼 값)이 pm이 된다.
    """
    started = time.perf_counter()
    file_groups = match_file(log_profile, path.name) or {}
    defaults = {k: v for k, v in file_groups.items() if k not in FILE_ONLY_GROUPS}
    header_re = re.compile(log_profile.header.regex)
    rules = [(rule, re.compile(rule.regex)) for rule in log_profile.rules]
    aliases = pm_aliases or {}

    events: List[ParsedEvent] = []
    rule_hits: Counter = Counter()
    lines = path.read_bytes().split(b"\n")
    if lines and lines[-1] == b"":  # 마지막 줄바꿈 뒤의 빈 조각
        lines.pop()

    offset = 0
    for line_no, raw in enumerate(lines, 1):
        line_offset, offset = offset, offset + len(raw) + 1
        text, decoded = _decode(raw.rstrip(b"\r"), log_profile.encodings)
        if line_no == 1:
            text = text.lstrip("﻿")  # UTF-8 BOM
        head = header_re.match(text)
        if head is None and log_profile.continuation and events:
            events[-1].message += "\n" + text
            continue

        base = {
            "event_id": make_event_id(source_root, source_file, line_no),
            "source_root": source_root,
            "source_file": source_file,
            "line_no": line_no,
            "byte_offset": line_offset,
            "log_type": log_profile.log_type,
            "profile_version": profile_version,
        }
        if head is None:
            events.append(
                ParsedEvent(
                    **base,
                    pm=pm,
                    message=text,
                    parse_status=ParseStatus.UNPARSED,
                    unparsed_reason="header_mismatch" if decoded else "decode_error",
                )
            )
            continue

        message = text[head.end() :]
        groups = {**defaults, **_named(head)}
        reasons = [] if decoded else ["decode_error"]
        ts = _parse_ts(groups.get("ts"), log_profile.header.ts_format, reasons)

        matched = _first_match(rules, message)
        if matched is None:
            events.append(
                ParsedEvent(
                    **base,
                    pm=pm,
                    ts=ts,
                    submodule=groups.get("submodule"),
                    message=message,
                    parse_status=ParseStatus.UNPARSED,
                    unparsed_reason=",".join(reasons + ["no_rule_matched"]),
                )
            )
            continue

        rule, found = matched
        rule_hits[rule.id] += 1
        groups.update(_named(found))

        line_pm = groups.get("module")
        line_pm = aliases.get(line_pm, line_pm) if line_pm is not None else None
        if pm is not None and line_pm is not None and line_pm != pm:
            reasons.append("pm_mismatch")

        level_letter = groups.get(log_profile.level_group) if log_profile.level_group else None
        if level_letter is not None and level_letter in log_profile.level_map:
            level, level_source = log_profile.level_map[level_letter], LevelSource.LOG
        else:
            if level_letter is not None:
                reasons.append("level_unmapped")
            level, level_source = rule.level or log_profile.level_default, LevelSource.RULE

        process_type = None
        if rule.event_type in PROCESS_EVENTS:
            process_type = log_profile.process_type_map.get(groups.get("submodule"))
            if process_type is None:
                reasons.append("process_type_unknown")

        events.append(
            ParsedEvent(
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
                params=_params(groups, rule.param_name),
                attrs={k: v for k, v in groups.items() if k not in NOT_ATTRS},
                parse_status=ParseStatus.PARTIAL if reasons else ParseStatus.OK,
                unparsed_reason=",".join(reasons) or None,
            )
        )

    counts = Counter(e.parse_status for e in events)
    stats = ParseStats(
        source_root=source_root,
        source_file=source_file,
        ok=counts[ParseStatus.OK],
        partial=counts[ParseStatus.PARTIAL],
        unparsed=counts[ParseStatus.UNPARSED],
        unparsed_reasons=dict(Counter(r for e in events if e.unparsed_reason for r in e.unparsed_reason.split(","))),
        rule_hits=dict(rule_hits),
        elapsed_ms=(time.perf_counter() - started) * 1000,
    )
    return events, stats


def _decode(raw: bytes, encodings: List[str]) -> Tuple[str, bool]:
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


def _params(groups: Dict[str, str], default_name: Optional[str]) -> List[Param]:
    if "param_value" not in groups:
        return []
    raw = groups["param_value"]
    try:
        value = float(raw)
    except ValueError:
        value = raw
    return [Param(name=groups.get("param_name") or default_name, value=value, unit=groups.get("param_unit"))]
