"""① 로그 목록, ② 실행 색인, ③에서 읽을 파일 고르기(docs/architecture/DATA_ARCHITECTURE.md 4장).

경로 틀은 분석 설정의 모듈별 로그 경로(FR-01)나 알람 로그 경로(FR-03)다. `{날짜}` 자리에 YYYYMMDD가 들어간다.
예: `D:\\EQLog\\{날짜}\\PM1`(폴더), `D:\\SCAMS\\Alarm\\{날짜}.log`(파일).
source_file은 `{날짜}` 앞부분이 가리키는 폴더 기준 상대 경로다.
"""

import ntpath
import os
import re
import stat
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Dict, List, Optional, Tuple

from parsing.engine import IncrementalRead, match_file, read_incremental
from parsing.models import PROCESS_EVENTS, DaySummary, EventType, LogFile, ParsedEvent
from parsing.profile import LogTypeProfile, ParsingProfile

DATE_TOKEN = "{날짜}"
LONG_PREFIX = "\\\\?\\"  # Windows 확장 경로 접두사(\\?\). 긴 경로를 열 때 쓴다(-475)
QUICK_MAX_FILES = 20  # 빠른 확인(FR-04)에서 종류마다 볼 파일 수 상한. 이름 묶음이 더 많으면 파일이 많은 묶음부터


def _split(template: str) -> Tuple[str, str]:
    if DATE_TOKEN not in template:
        raise ValueError(f"경로 틀에 {DATE_TOKEN} 자리가 없다: {template}")
    prefix, suffix = template.split(DATE_TOKEN, 1)
    return prefix, suffix


def os_path(path: str) -> Path:
    """-475: Windows에서 260자(MAX_PATH)를 넘는 로그 경로도 stat·열기가 되도록 절대 경로에 확장 경로 접두사를 붙인다.
    설비 PC는 보통 긴 경로 설정(LongPathsEnabled)이 꺼져 있어, 접두사 없이는 긴 파일의 stat이 FileNotFoundError를 내
    목록에서 지워진 파일처럼 경고 없이 빠졌다. 접두사는 경로 정규화를 끄므로 먼저 절대 경로로 정규화한다. 다른 OS는 그대로."""
    if os.name != "nt":
        return Path(path)
    full = ntpath.abspath(path)
    if full.startswith(LONG_PREFIX):
        return Path(full)
    return Path(LONG_PREFIX + "UNC\\" + full[2:] if full.startswith("\\\\") else LONG_PREFIX + full)


def plain_path(path) -> Path:
    """사람에게 보이거나 OS가 접두사 없이 돌려준 경로와 비교할 때 쓰는 꼴: 확장 경로 접두사를 뗀다."""
    text = str(path)
    if text.startswith(LONG_PREFIX + "UNC\\"):
        return Path("\\\\" + text[len(LONG_PREFIX) + 4:])
    return Path(text[len(LONG_PREFIX):] if text.startswith(LONG_PREFIX) else text)


def root_dir(template: str) -> Path:
    """source_file의 기준 폴더. `{날짜}` 앞부분이 폴더 이름 중간에서 끝나도 그 폴더의 부모가 된다.
    Windows에서는 확장 경로라 그 아래 파일 경로(root_dir / source_file)는 길이와 상관없이 열린다(-475)."""
    prefix, _ = _split(template)
    return os_path(prefix + "x").parent


def _reachable_root(template: str) -> Path:
    """기준 폴더가 없으면(없는 드라이브, 끊긴 공유 폴더) 오류를 낸다. 빈 목록으로 두면 "로그 없음"과 구분되지 않는다."""
    base = root_dir(template)
    if not stat.S_ISDIR(base.stat().st_mode):
        raise FileNotFoundError(f"로그 기준 폴더에 접근할 수 없다: {plain_path(base)}")
    return base


def list_dates(template: str, month: Optional[str] = None) -> List[str]:
    """로그가 있는 날짜(YYYYMMDD)를 오름차순으로. 폴더·파일 이름만 본다. month(YYYYMM)를 주면 그 달만 본다."""
    return [date for date, _ in dated_paths(template, month)]


def dated_paths(template: str, month: Optional[str] = None) -> List[Tuple[str, os.stat_result]]:
    """list_dates와 같은 날짜와 그 경로의 stat. 경로 조회 작업자가 식별값에 다시 stat하지 않게 함께 준다(-549).

    날짜마다 경로 종류를 stat하므로 달을 먼저 거른다. 공유 경로(Wi-Fi SMB)에서 2년 치 729개를 모두 stat하면
    날짜당 7~54ms라 한 달 달력 조회가 경로 조회 제한(5초)을 넘었다.
    """
    prefix, suffix = _split(template)
    base = _reachable_root(template)
    head = Path(prefix + "x").name[:-1]  # `{날짜}` 바로 앞, 같은 이름 안의 글자(예: "log_")
    dates = {}
    for child in base.iterdir():
        date = child.name[len(head) : len(head) + 8]
        if child.name.startswith(head) and re.fullmatch(r"\d{8}", date) and (month is None or date.startswith(month)):
            try:
                datetime.strptime(date, '%Y%m%d')
            except ValueError:
                continue
            try:
                info = os_path(prefix + date + suffix).stat()
            except FileNotFoundError:
                continue
            if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
                raise OSError('Unsupported log path kind.')
            dates[date] = info
    return sorted(dates.items())


def list_files(template: str, date: str, profile: Optional[ParsingProfile], source_root: str) -> List[LogFile]:
    """그날의 로그 파일 목록. 파일 내용은 읽지 않는다. 그날 폴더가 없으면 빈 목록, 기준 폴더가 없으면 오류다."""
    prefix, suffix = _split(template)
    base = _reachable_root(template)
    day = os_path(prefix + date + suffix)  # base와 같은 꼴이어야 relative_to가 된다
    try:
        day_info = day.stat()
    except FileNotFoundError:
        return []
    if stat.S_ISREG(day_info.st_mode):  # 알람처럼 날짜마다 파일 하나
        found = [(day, day_info)]
    elif stat.S_ISDIR(day_info.st_mode):
        found = _scan_files(day, base)
        # 이름 문자열로 정렬한다. Path 비교는 Windows에서만 대소문자를 무시해 순서가 OS마다 달라진다
        found.sort(key=lambda item: item[0].name)
    else:
        raise OSError('Unsupported log path kind.')
    files = []
    for path, info in found:
        log_type, groups, is_process = _classify(profile, path.name) if profile is not None else (None, {}, False)
        files.append(
            LogFile(
                source_root=source_root,
                source_file=path.relative_to(base).as_posix(),
                date=date,
                hour=int(groups["hour"]) if "hour" in groups else None,
                log_type=log_type,
                is_process_file=is_process,
                size=info.st_size,
                mtime=info.st_mtime,
            )
        )
    return files


RECENT_WRITE_S = 2 * 3600  # 폴더 목록의 수정 시각이 이보다 최근인 파일은 설비가 아직 쓰는 중일 수 있어 따로 묻는다(-550)


def _scan_files(day: Path, base: Path) -> List[Tuple[Path, os.stat_result]]:
    """폴더 안의 일반 파일과 그 크기·수정 시각. 폴더를 한 번 읽을 때 받는 값을 쓴다(-510).

    Windows에서 os.scandir의 항목 정보(DirEntry.stat)는 폴더를 읽을 때 함께 오므로 파일마다 따로 묻지 않는다.
    공유 경로(SMB)에서는 파일 하나를 따로 stat·resolve할 때마다 왕복이 생겨 2천 개 남짓한 하루 폴더도
    경로 조회 제한(5초)을 넘겼다.

    단, 쓰는 쪽(설비)이 열어 둔 파일은 폴더 목록 크기가 쓰는 쪽이 닫을 때까지 옛 값이다(11-10 실측 51,000 vs 58,000,
    읽기만 하는 핸들은 영향 없음). 그 값이면 읽을 때 SOURCE_CHANGED로 작업이 실패한다. 그래서 폴더 목록의 수정 시각이
    최근 2시간 안인 파일만 따로 묻는다(-550). 날짜 폴더 단위(오늘·어제)로 물으면 어제 폴더 2천 개를 다 물어 Wi-Fi 공유에서
    15초~2분이 걸린다. shortcut: 설비가 한 파일을 2시간 넘게 닫지 않고 쓰면 옛 크기를 쓰고 읽을 때 SOURCE_CHANGED로
    보이게 실패한다. 시간마다 새 파일을 여는 SEMES 로그 구조에서는 생기지 않을 것으로 본다(실제 설비 미확인).
    링크 파일만 따라가 크기를 읽고, 기준 폴더 밖을 가리키면 거부한다.
    """
    found = []
    base_real = None
    recent = time.time() - RECENT_WRITE_S
    with os.scandir(day) as entries:
        for entry in entries:
            path = Path(entry.path)
            try:
                if entry.is_symlink():
                    info = path.stat()  # 링크가 가리키는 파일의 크기·시각
                    base_real = base_real or base.resolve()
                    if not path.resolve().is_relative_to(base_real):
                        raise PermissionError("링크가 기준 폴더 밖을 가리킨다")
                else:
                    info = entry.stat(follow_symlinks=False)
                    if info.st_mtime >= recent:  # 쓰는 중일 수 있다: 실제 크기를 따로 묻는다
                        info = path.stat()
            except FileNotFoundError:  # 열거한 뒤 지워졌거나 끊긴 링크다. 다른 오류는 부분 목록이 되지 않게 그대로 올린다
                continue
            if stat.S_ISREG(info.st_mode):
                found.append((path, info))
    return found


def quick_check_files(files: List[LogFile]) -> List[LogFile]:
    """빠른 확인(FR-04)에 넘길 파일. 종류마다 파일 이름 묶음(이름에서 숫자를 뗀 것: FUNC_FNC_PROC_, Submodule_, sequence_ …)별로
    가장 큰 파일 하나를 고른다. 종류마다 첫 파일만 보면 이름순이라 submodule은 공정 파일만 골라 함수 줄을 한 줄도 못 본다(-257).
    종류를 모르는 파일은 읽지 않고 이름만 보고하므로 모두 넘긴다. 순서는 받은 목록 그대로다."""
    groups: Dict[Tuple[str, str], List[LogFile]] = {}
    for f in files:
        if f.log_type is not None:
            groups.setdefault((f.log_type, re.sub(r"\d+", "", PurePosixPath(f.source_file).name)), []).append(f)
    picked, taken = set(), Counter()
    for (log_type, _), members in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if taken[log_type] < QUICK_MAX_FILES:
            taken[log_type] += 1
            picked.add(id(max(members, key=lambda f: f.size)))  # 같은 크기면 목록에서 앞선 파일
    return [f for f in files if f.log_type is None or id(f) in picked]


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


def index_day(
    template: str,
    date: str,
    profile: ParsingProfile,
    source_root: str,
    pm: Optional[str] = None,
    pm_aliases: Optional[Dict[str, str]] = None,
) -> List[IncrementalRead]:
    """② 날짜 하나의 실행 색인. 그날 시작한 공정의 공정 줄만 낸다(FR-02).

    공정 줄은 그날 첫 process_run부터 다음 날 첫 process_run 앞까지다. PM은 웨이퍼를 한 장씩 처리하므로(4.1장)
    그날 첫 Run 앞의 줄은 전날 공정의 끝이고, 다음 날 첫 Run 앞의 줄은 자정을 넘긴 그날 공정의 끝이다.
    그래서 다음 날 공정 파일도 읽는다. 그날 파일은 모두 돌려주고, 다음 날 파일은 그날 공정의 줄이 있을 때만 넣는다.
    시각이 없는 공정 줄은 어느 공정 것인지 몰라 뺀다.
    """
    # 자정 뒤 시작한 POST는 다음 날 목록에 들어간다. PROC·POST는 별개 공정이라 날짜를 각자 따른다(설계 4.4).
    today = index_processes(template, list_files(template, date, profile, source_root), profile, pm, pm_aliases)
    next_date = (datetime.strptime(date, "%Y%m%d") + timedelta(days=1)).strftime("%Y%m%d")
    tomorrow = index_processes(template, list_files(template, next_date, profile, source_root), profile, pm, pm_aliases)
    start, stop = _first_run(today), _first_run(tomorrow)

    def mine(e: ParsedEvent) -> bool:
        return start is not None and e.ts is not None and start <= e.ts and (stop is None or e.ts < stop)

    today = [r._replace(events=[e for e in r.events if mine(e)]) for r in today]
    tail = [r._replace(events=[e for e in r.events if mine(e)]) for r in tomorrow]
    return today + [r for r in tail if r.events]


def _first_run(reads: List[IncrementalRead]) -> Optional[str]:
    return min((e.ts for r in reads for e in r.events if e.event_type is EventType.PROCESS_RUN and e.ts), default=None)


def files_in_range(template: str, start: str, end: str, profile: ParsingProfile, source_root: str) -> List[LogFile]:
    """③에서 읽을 파일: 공정의 시간 범위 [start, end]에 걸친 파일을 날짜를 넘어 고른다(4장 파일 경계).

    start·end는 ParsedEvent.ts 형식의 현지 시각이다. End가 없는 실행은 다음 공정 직전이나 지금 시각을 end로 준다.
    시간 파일은 그 한 시간이 범위와 겹치면, 날짜별 파일(알람처럼 시간이 없는 파일)은 그 날짜가 범위에 들면 넣는다.
    종류를 모르는 파일(log_type 없음)도 시간을 모르므로 날짜로 넣는다. ③은 그 파일을 읽지 않고 unknown_log_type
    실패로 돌려주고, BE는 log_file에 log_type 없이 남긴다. 빼 버리면 근거 파일이 빠진 것을 아무도 모른다.
    """
    first, last = datetime.fromisoformat(start), datetime.fromisoformat(end)
    if last < first:
        raise ValueError(f"끝이 시작보다 이르다: {start} > {end}")
    files: List[LogFile] = []
    day = first.date()
    while day <= last.date():
        for f in list_files(template, day.strftime("%Y%m%d"), profile, source_root):
            slot = None if f.hour is None else datetime(day.year, day.month, day.day, f.hour)
            if slot is None or (slot <= last and first < slot + timedelta(hours=1)):
                files.append(f)
        day += timedelta(days=1)
    return files


def source_file_window(template: str, source_file: str, profile: ParsingProfile,
                       log_type: str) -> Optional[Tuple[datetime, datetime]]:
    """Recover a saved file's catalog time slot without reopening the source."""
    if DATE_TOKEN not in template:
        return None
    relative = os_path(template).relative_to(root_dir(template)).as_posix()
    pattern = re.escape(relative).replace(re.escape(DATE_TOKEN), r"(\d{8})")
    match = re.fullmatch(pattern + r"(?:/[^/]+)?", source_file)
    if match is None:
        return None
    try:
        day = datetime.strptime(match[1], "%Y%m%d")
    except ValueError:
        return None
    kind, groups, _ = _classify(profile, PurePosixPath(source_file).name)
    if kind != log_type:
        return None
    hour = groups.get("hour")
    try:
        if hour is None:
            return day, day + timedelta(days=1)
        start = day.replace(hour=int(hour))
        return start, start + timedelta(hours=1)
    except OverflowError:
        return None


def summarize_day(date: str, files: List[LogFile], process_events: List[ParsedEvent]) -> DaySummary:
    times = [e.ts for e in process_events if e.ts]
    recipes = {e.attrs["recipe"] for e in process_events if e.event_type is EventType.PROCESS_RUN and "recipe" in e.attrs}
    return DaySummary(
        date=date,
        file_count=len(files),
        first_ts=min(times, default=None),
        last_ts=max(times, default=None),
        recipes=sorted(recipes),
        unknown_files=sorted(f.source_file for f in files if f.log_type is None),
    )


# 모듈 등록 전 로그 루트 탐색(-251). 11-02 금준영: 루트만 고르면 최신 기록을 알아서 훑어 후보를 보여 주고,
# 다른 날짜는 사용자가 고른다(화면에 늘 "다른 날짜에서 찾기")
DISCOVER_RECENT = 30      # 이름순으로 가장 최근 날짜 폴더 몇 개를 훑는지(기간이 아니라 개수)
DISCOVER_FILES = 5        # 모듈마다 로그에 적힌 PM 이름을 확인할 파일 수
DISCOVER_LINES = 50       # 파일마다 읽는 앞줄 수
DISCOVER_BYTES = 64 * 1024


def discover_modules(selected: str, profile: ParsingProfile, target_date: Optional[str] = None,
                     recent: int = DISCOVER_RECENT) -> dict:
    """로그 루트(Base Log Path) 하나에서 모듈 후보를 찾는다. 구조는 1차 멘토링 기록의 `Base\\YYYYMMDD\\<모듈 폴더>\\`다.

    모듈은 폴더 이름으로 고른다(파일을 열지 않는다). 날짜를 주지 않으면 가장 최근 날짜 폴더 `recent`개를 훑는다.
    모듈마다 가장 최근 날짜의 파일 앞부분에서 줄 머리의 module 값을 세어, 폴더 이름과 따로 로그에 적힌 PM 이름과
    근거(파일·행)를 붙인다. 둘은 다를 수 있다(폴더 PM1, 로그 Module1). 날짜 폴더 바로 아래에 로그 파일이 있으면(멘토 더미)
    폴더 없는 모듈 하나(`Base\\{날짜}`)로 본다. 날짜 폴더 자체를 고르면 그 부모를 루트로 보고 그 날짜만 본다.
    결과는 후보다. 등록은 사용자가 확정한다.

    state: found · no_modules(날짜 폴더는 있는데 모듈이 없음) · date_missing(준 날짜의 폴더가 없음) · no_dates(날짜 폴더가 없음)
    """
    base = Path(selected)
    if target_date is None and _is_date(base.name):
        base, target_date = base.parent, base.name
    if not stat.S_ISDIR(base.stat().st_mode):
        raise FileNotFoundError(f"로그 루트 폴더에 접근할 수 없다: {base}")
    with os.scandir(base) as entries:  # 항목 종류는 폴더를 읽을 때 함께 온다(-510, 날짜 폴더가 몇 년 치여도 왕복 없음)
        dates = sorted(entry.name for entry in entries if _is_date(entry.name) and entry.is_dir())
    result = {"root": str(base), "date_count": len(dates), "oldest_date": dates[0] if dates else None,
              "newest_date": dates[-1] if dates else None, "scanned_dates": [], "modules": [],
              "sampled_files": 0, "sampled_lines": 0}
    if not dates:
        return {"state": "no_dates", **result}
    if target_date is not None:
        scanned = [target_date] if target_date in dates else []
    else:
        scanned = dates[-recent:] if recent > 0 else []
    result["scanned_dates"] = scanned
    if not scanned:
        return {"state": "date_missing", **result}
    seen: Dict[str, List[str]] = {}  # 폴더 이름("": 날짜 폴더 바로 아래 파일) → 그 모듈이 있는 날짜
    for date in scanned:
        with os.scandir(base / date) as entries:
            children = [(entry.name, entry.is_dir(), entry.is_file()) for entry in entries]
        for name, is_dir, _ in children:
            if is_dir:
                seen.setdefault(name, []).append(date)
        if any(is_file for _, _, is_file in children):  # 모듈 폴더와 파일이 섞여 있어도 파일을 버리지 않는다
            seen.setdefault("", []).append(date)
    for folder in sorted(seen):
        template = str(base / DATE_TOKEN / folder) if folder else str(base / DATE_TOKEN)
        days = seen[folder]
        names, files, lines = _sample_pm_names(template, days[-1], profile)
        result["sampled_files"] += files
        result["sampled_lines"] += lines
        result["modules"].append({"folder": folder or None, "path_template": template, "first_date": days[0],
                                  "last_date": days[-1], "date_count": len(days), "log_names": names})
    return {"state": "found" if result["modules"] else "no_modules", **result}


def _is_date(name: str) -> bool:
    if not re.fullmatch(r"\d{8}", name):
        return False
    try:
        datetime.strptime(name, "%Y%m%d")
    except ValueError:
        return False
    return True


def _sample_pm_names(template: str, date: str, profile: ParsingProfile) -> Tuple[List[dict], int, int]:
    """그날 파일 앞부분의 줄 머리 module 값별 줄 수와 근거(최대 3개). (후보, 읽은 파일 수, 읽은 줄 수)."""
    headers = [re.compile(t.header.regex) for t in profile.log_types]
    headers = [regex for regex in headers if "module" in regex.groupindex]
    if not headers:  # 줄 머리에 PM 이름이 없는 프로파일이면 폴더 이름만 후보다
        return [], 0, 0
    root = root_dir(template)
    found: Dict[str, dict] = {}
    files = [f for f in list_files(template, date, profile, "discover") if f.log_type]
    read = lines = 0
    for log_file in files:
        if read == DISCOVER_FILES:
            break
        try:
            with (root / log_file.source_file).open("rb") as stream:
                head = stream.read(DISCOVER_BYTES)
        except OSError:  # 설비가 잠갔거나 목록 뒤 지워진 파일 하나로 루트 전체가 '권한 없음'이 되지 않게 다음 파일을 본다(-265)
            continue
        read += 1
        rows = head.split(b"\n")
        if len(head) == DISCOVER_BYTES or rows[-1] == b"":  # 줄바꿈 뒤 빈 꼬리, 크기 제한에 잘린 줄은 뺀다
            rows = rows[:-1]
        for line_no, raw in enumerate(rows[:DISCOVER_LINES], 1):
            lines += 1
            text = raw.rstrip(b"\r").decode("utf-8", "replace").lstrip("\ufeff")
            match = next((m for m in (regex.match(text) for regex in headers) if m and m["module"]), None)
            if match is None:
                continue
            entry = found.setdefault(match["module"], {"pm": match["module"], "line_count": 0, "evidence": []})
            entry["line_count"] += 1
            if len(entry["evidence"]) < 3:
                entry["evidence"].append({"source_file": log_file.source_file, "line_no": line_no})
    return sorted(found.values(), key=lambda item: (-item["line_count"], item["pm"])), read, lines


def _classify(profile: ParsingProfile, file_name: str) -> Tuple[Optional[str], Dict[str, str], bool]:
    for log_type in profile.log_types:
        groups = match_file(log_type, file_name)
        # 이름 규칙에 맞아도 시간이 0~23이 아니면(Heater_32.log) 그 종류 파일이 아니다. 목록 전체를 실패시키지 않고 다음 종류를 본다(-265)
        if groups is not None and _hour_ok(groups.get("hour")):
            return log_type.log_type, groups, _is_process_file(log_type, file_name)
    return None, {}, False


def _hour_ok(hour: Optional[str]) -> bool:
    return hour is None or (hour.isdecimal() and int(hour) < 24)


def _is_process_file(log_type: LogTypeProfile, file_name: str) -> bool:
    return any(re.match(p, file_name) for p in log_type.process_file_patterns)
