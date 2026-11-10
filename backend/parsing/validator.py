"""프로파일 검증기. 읽는 방법 화면의 빠른 확인(FR-04)과 프로파일 검토 화면(FR-05)의 수치를 정답 없이 낸다
(docs/architecture/DATA_ARCHITECTURE.md 7장).

줄마다 엔진으로 읽은 뒤 다음을 본다.
- 어느 규칙이 걸었는지와 규칙별 실행 시간. 엔진과 같은 순서로 규칙을 다시 맞춰 본다
- 유형별 필수 값, 뽑은 값의 형식, 원문이 그 규칙의 템플릿 모양인지
- 어느 규칙에도 안 걸린 줄 중 어떤 규칙의 템플릿 모양인 줄(그 규칙이 걸렀어야 할 수 있는 줄)
- 템플릿의 한 <*> 자리에 서로 다른 문장 몇 종을 묶은 규칙(줄은 모두 통과해도 이벤트 종류를 가를 수 없다)
하나라도 어긋난 줄은 통과로 치지 않는다. 그래서 아무 줄에나 걸리는 규칙을 넣어도 성공률이 부풀지 않는다.
정규식은 작업자 프로세스에서만 돈다. 폭주하면 9장의 파일당 시간 제한으로 그 파일만 실패한다.
"""

import re
import time
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from typing import Dict, Iterable, List, Literal, NamedTuple, Optional, Tuple

from pydantic import BaseModel, ConfigDict

from parsing.engine import match_file, parse_file
from parsing.models import EventType, LogFile, ParsedEvent, ParseStatus
from parsing.profile import LogTypeProfile, MessageRule, ParsingProfile
from parsing.runner import FileJob, run_jobs
from parsing.template_spans import named_spans

# 유형마다 꼭 뽑아야 하는 값. 모든 유형에 ts가 더해진다. ParsedEvent 필드가 아닌 이름은 attrs의 고정 이름이다(6.1장).
REQUIRED: Dict[EventType, Tuple[str, ...]] = {
    EventType.PROCESS_RUN: ("submodule", "recipe"),
    EventType.PROCESS_END: ("submodule", "status"),
    EventType.PROCESS_RESULT: ("submodule", "status"),
    EventType.PROCESS_NOTE: ("submodule",),
    EventType.STEP_RUN: ("submodule", "step_no"),
    EventType.FUNCTION_RUN: ("submodule", "function"),
    EventType.FUNCTION_END: ("submodule", "function", "status"),
    EventType.SUBFUNCTION_START: ("subfunction",),
    EventType.SUBFUNCTION_END: ("subfunction",),
    EventType.RUNTIME: ("params",),
    EventType.PARAM: ("params",),
    EventType.ALARM_ACT: ("pm", "alarm_id"),  # 알람은 한 파일에 여러 PM이 섞여 PM을 줄에서 읽는다
    EventType.ALARM_CLR: ("pm", "alarm_id"),
    EventType.ALARM_RCV: ("pm", "alarm_id"),
}
# SEMES 공정 줄은 "Run PROCESS …"·"End PROCESS mode […]"꼴로도 찍힌다. 함수 규칙이 이 줄을 받으면 공정이 ②에서 통째로 빠진다
PROCESS_WORD = "PROCESS"
ALARM_ID = re.compile(r"[\w.-]+")  # 한 토큰이면 된다. 자릿수는 로그마다 다르다(형식 예시 7자리, 더미 4자리)
SLOW_MS = 10.0  # 한 줄을 맞춰 보는 데 이보다 오래 걸린 규칙은 검토가 필요하다
EXAMPLES = 3  # 사유마다 남기는 원문 예시 수
ANCHORED_END = re.compile(r"(?<!\\)\$$|\\Z$")  # 파일 이름 규칙이 끝까지 맞추는지(끝의 $가 글자 \$가 아님)
# 이름 없는 <*> 자리의 값을 형태로 묶어(_forms) 2~8형태이고 그중 문장 형태가 있으면 서로 다른 문장을 한 규칙에
# 묶은 것이다(broad_slot). 더 많으면 자유 글로 본다. 한 단어 값(HTTPS/SOCKS5)만 다른 것은 한 형태라 걸지 않는다
SENTENCE_WORDS = 3  # 문장 형태: 세 단어 이상이고 고정 단어가 둘 이상
BROAD_SHAPES = 8
WORD = re.compile(r"[A-Za-z]+")
PUNCT = ".,:;!?()[]'\""


class LineExample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_file: str
    line_no: int
    message: str


class RuleReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_id: str
    event_type: EventType
    hits: int  # 이 규칙에 걸린 줄
    passed: int  # 그중 필수 값·형식·템플릿까지 맞은 줄
    problems: Dict[str, int] = {}  # 통과 못 한 사유 → 줄 수
    near_miss: int = 0  # 어느 규칙에도 안 걸렸지만 이 규칙의 템플릿 모양인 줄
    # 걸린 줄이 0인데, 이 규칙보다 넓은 앞 규칙이 먼저 가져간 줄 중 이 규칙도 읽을 수 있었던 줄 수(앞 규칙 → 줄 수). 순서를 바꿔야 한다
    shadowed_by: Dict[str, int] = {}
    total_ms: float
    slowest_ms: float  # 가장 오래 걸린 한 줄
    review: List[str] = []  # 검토가 필요한 사유: problems의 사유, near_miss, shadowed, broad_slot, slow
    examples: List[LineExample] = []  # 통과 못 한 줄, near_miss 줄, 가려진 줄, 한 자리에 묶인 문장 모양마다 한 줄의 예시


class LogTypeReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    log_type: str
    files: int
    failed_files: Dict[str, str] = {}  # source_file → 실패 사유(timeout 등). 그 파일의 줄은 세지 않는다
    total: int
    passed: int
    info: int  # passed 중 info 유형. 성공률과 따로 보여 준다
    rate: float  # passed / total
    verdict: Literal["all", "partial", "none"]  # 모두 읽음 / 일부 / 맞지 않음
    unmatched: Dict[str, int] = {}  # 어느 규칙에도 안 걸린 줄의 사유별 수
    unmatched_examples: Dict[str, List[LineExample]] = {}
    event_counts: Dict[str, int] = {}  # 통과한 줄의 유형별 수. Run·End 수를 맞춰 볼 때 쓴다
    alarm_unpaired: Dict[str, int] = {}  # act_without_clr, clr_without_act. (PM, 알람 ID)마다 센다
    # continuation으로 앞 기록에 붙은 줄. total에는 들지 않는다. 줄 머리가 조금 다른 줄도 여기에 숨을 수 있어 예시를 남긴다
    continued: int = 0
    continued_examples: List[LineExample] = []
    # ts_format_mismatch 줄의 시각 값(서로 다른 값만). 사유만으로는 어떤 값이 형식과 안 맞았는지 모른다
    ts_examples: List[str] = []
    rules: List[RuleReport]
    open_file_patterns: List[str] = []  # 끝이 고정되지 않은 파일 이름 규칙. 사본(.1, .bak)도 같은 파일로 읽힌다


class ProfileReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile_version: str
    max_lines: Optional[int] = None  # 빠른 확인이면 200
    can_proceed: bool  # alarm이 아닌 종류가 하나라도 '맞지 않음'이면 다음 단계로 못 간다(FR-04)
    log_types: List[LogTypeReport]
    unknown_files: List[str] = []  # 어느 파일 이름 규칙에도 안 맞아 읽지 않은 파일(source_file). 이름 규칙이 좁을 수 있다
    # 둘 이상의 종류 이름 규칙에 맞는 파일 → 맞은 종류들. 앞 종류로 읽었다. 이름 규칙이 넓어 종류가 조용히 틀어질 수 있다
    ambiguous_files: Dict[str, List[str]] = {}


def check_profile(
    jobs: Iterable[FileJob],
    profile: ParsingProfile,
    *,
    pm_aliases: Optional[Dict[str, str]] = None,
    max_lines: Optional[int] = None,
    workers: Optional[int] = None,
    timeout_s: float = 30.0,
    check_dates: bool = True,
    cancel_event=None,
    mp_context=None,
) -> ProfileReport:
    """프로파일을 파일들에 돌려 검토 수치를 낸다. 빠른 확인은 catalog.quick_check_files가 고른 파일(종류·이름 묶음마다 대표 하나)과 max_lines=200을 넘긴다.

    max_lines는 파일마다 적용한다. 파일을 하나도 넘기지 않은 종류도 '맞지 않음'으로 보고에 들어간다.
    종류를 모르는 파일(log_type 없음)은 읽지 않고 이름만 unknown_files에 남긴다. 빠른 확인에도 모두 넘긴다.
    check_dates=False는 시각의 날짜를 파일 날짜와 비교하지 않는다. 날짜별 파일이 아닌 공개 로그(여러 날에 걸친 한 파일)에 쓴다.
    """
    by_type = {t.log_type: t for t in profile.log_types}
    jobs = list(jobs)
    items = [
        (job, dict(path=job.path, log_file=job.log_file, log_profile=by_type[job.log_file.log_type],
                   profile_version=profile.version_id, pm=job.pm, pm_aliases=pm_aliases, max_lines=max_lines,
                   check_dates=check_dates))
        for job in jobs
        if job.log_file.log_type is not None
    ]
    results = defaultdict(list)
    for job, value, error in run_jobs(items, check_file, workers=workers, timeout_s=timeout_s,
                                     cancel_event=cancel_event, mp_context=mp_context):
        results[job.log_file.log_type].append((job.log_file.source_file, value, error))
    # 작업자가 끝나는 순서는 실행마다 다르다. 파일 이름순으로 합쳐야 같은 입력이면 같은 보고서가 나온다(-257)
    reports = [_summarize(t, sorted(results[t.log_type], key=lambda r: r[0])) for t in profile.log_types]
    return ProfileReport(
        profile_version=profile.version_id,
        max_lines=max_lines,
        can_proceed=all(r.verdict != "none" for r in reports if r.log_type != "alarm"),
        log_types=reports,
        unknown_files=sorted(job.log_file.source_file for job in jobs if job.log_file.log_type is None),
        ambiguous_files=_ambiguous(jobs, profile),
    )


def _ambiguous(jobs: List[FileJob], profile: ParsingProfile) -> Dict[str, List[str]]:
    """둘 이상의 종류 이름 규칙에 맞는 파일 → 맞은 종류들(-259). 분류는 앞 종류로 하므로 뒤 종류는 그 파일을 받지 못한다."""
    found = {}
    for job in jobs:
        if job.log_file.log_type is not None:
            name = PurePosixPath(job.log_file.source_file).name
            matched = [t.log_type for t in profile.log_types if match_file(t, name) is not None]
            if len(matched) > 1:
                found[job.log_file.source_file] = matched
    return dict(sorted(found.items()))


def _open_patterns(log_profile: LogTypeProfile) -> List[str]:
    """끝이 $(또는 \\Z)로 고정되지 않은 파일 이름 규칙(-259). sequence_10.log.1 같은 사본도 그 시간 파일로 읽혀 이벤트가 두 번 들어간다."""
    return [p for p in log_profile.file_patterns + log_profile.process_file_patterns if not ANCHORED_END.search(p)]


class _Line(NamedTuple):
    """줄 하나의 판정. 작업자가 만들어 부모로 보낸다."""

    source_file: str
    line_no: int
    message: str  # 예시로 쓸 줄만 채운다
    event_type: Optional[EventType]
    rule_id: Optional[str]  # 건 규칙. 안 걸렸으면 None
    problems: Tuple[str, ...]  # 비어 있고 rule_id가 있으면 통과
    near_miss: Optional[str] = None  # 안 걸린 줄인데 템플릿 모양이 맞는 규칙
    alarm: Optional[Tuple[str, Optional[str], str]] = None  # 통과한 ACT·CLR 줄의 (유형, PM, 알람 ID)
    also: Tuple[str, ...] = ()  # rule_id 뒤에서 이 줄에 함께 맞은 규칙. 엔진은 쓰지 않는다
    continued: int = 0  # continuation으로 이 기록에 붙은 줄 수
    glued: str = ""  # 붙은 첫 줄. 예시로 쓴다
    ts_raw: str = ""  # 형식에 안 맞은 시각 값(엔진의 attrs.ts_raw)
    slots: Tuple[Tuple[int, Tuple[str, ...]], ...] = ()  # 이름 없는 <*> 자리마다 (자리 번호, 글자로만 된 단어들)


def check_file(
    path: Path,
    log_file: LogFile,
    *,
    log_profile: LogTypeProfile,
    profile_version: str,
    pm: Optional[str] = None,
    pm_aliases: Optional[Dict[str, str]] = None,
    max_lines: Optional[int] = None,
    check_dates: bool = True,
) -> Tuple[List[_Line], Dict[str, List[float]]]:
    """파일 하나를 줄마다 판정한다. 작업자에서 돈다. (판정 목록, 규칙별 [합계 ms, 가장 느린 한 줄 ms])를 돌려준다."""
    events, _ = parse_file(
        path, source_root=log_file.source_root, source_file=log_file.source_file, log_profile=log_profile,
        profile_version=profile_version, pm=pm, pm_aliases=pm_aliases, max_lines=max_lines,
    )
    rules = [(rule, re.compile(rule.regex), _parts(rule.template)) for rule in log_profile.rules]
    timing = {rule.id: [0.0, 0.0] for rule in log_profile.rules}
    # 연도 없는 시각(공개 로그의 "10.30 16:49:06")은 1900년으로 읽혀 파일 날짜와 비교할 수 없다
    file_date = log_file.date if check_dates and re.search(r"%[Yy]", log_profile.header.ts_format or "") else None
    lines = [_judge(event, rules, timing, file_date) for event in events]
    seen = set()
    for i, line in enumerate(lines):  # 형태 예시는 값마다 처음 나온 줄이면 된다. 부모로 보내는 글을 줄인다
        if line.slots and not (line.problems or line.also):
            key = (line.rule_id, line.slots)
            if key in seen:
                lines[i] = line._replace(message="")
            seen.add(key)
    return lines, timing


def _judge(event: ParsedEvent, rules, timing, file_date: Optional[str]) -> _Line:
    reasons = tuple(event.unparsed_reason.split(",")) if event.unparsed_reason else ()
    message, *rest = event.message.split("\n")  # 규칙은 첫 줄에만 맞춘다. 나머지는 continuation으로 붙은 줄이다
    carry = dict(continued=len(rest), glued=rest[0] if rest else "", ts_raw=event.attrs.get("ts_raw", ""))
    if event.parse_status is ParseStatus.UNPARSED and "no_rule_matched" not in reasons:  # 줄 머리부터 안 맞았다
        return _Line(event.source_file, event.line_no, message, None, None, reasons, **carry)
    # 엔진은 맨 앞에 맞은 규칙만 쓴다. 뒤 규칙도 끝까지 맞춰 봐야 앞 규칙에 가려진 규칙을 찾는다
    matched = []
    for rule, rx, parts in rules:
        started = time.perf_counter()
        found = rx.match(message)
        ms = (time.perf_counter() - started) * 1000
        if ms > SLOW_MS:  # 다른 프로그램에 CPU를 뺏겼을 수 있어 한 번 더 재서 짧은 쪽을 쓴다
            started = time.perf_counter()
            rx.match(message)
            ms = min(ms, (time.perf_counter() - started) * 1000)
        spent = timing[rule.id]
        spent[0], spent[1] = spent[0] + ms, max(spent[1], ms)
        if found:
            matched.append((rule, parts, found))
    if not matched:
        near = next((r.id for r, _, p in rules if not _generic(p) and _fits(p, message)), None)
        return _Line(event.source_file, event.line_no, message, None, None, reasons, near_miss=near, **carry)

    (rule, parts, found), also = matched[0], tuple(r.id for r, _, _ in matched[1:])
    values = _slots(parts, message)
    problems = reasons + tuple(_problems(event, rule, parts, values, file_date))
    slots = () if values is None or _generic(parts) else _slot_words(values, found)
    alarm = None
    if not problems and rule.event_type in (EventType.ALARM_ACT, EventType.ALARM_CLR):
        alarm = (rule.event_type.value, event.pm, event.attrs["alarm_id"])
    keep = message if problems or also or slots else ""  # 가려진 규칙·묶인 문장의 예시가 될 수 있는 줄도 남긴다
    return _Line(event.source_file, event.line_no, keep, rule.event_type, rule.id, problems, alarm=alarm, also=also,
                 slots=slots, **carry)


def _problems(event: ParsedEvent, rule: MessageRule, parts: List[str], values: Optional[List[str]],
              file_date: Optional[str]) -> List[str]:
    """values: 템플릿 <*> 자리의 값(_slots). 템플릿 모양이 아니면 None이다."""
    found = []
    if _generic(parts):
        found.append("generic_template")
    elif values is None:
        found.append("template_mismatch")
    for name in ("ts",) + REQUIRED.get(rule.event_type, ()):
        if not (getattr(event, name) if name in ParsedEvent.model_fields else event.attrs.get(name)):
            found.append(f"missing:{name}")
    if file_date and event.ts and event.ts[:10].replace("-", "") != file_date:
        found.append("bad_format:ts")  # 날짜로는 읽혔지만 파일의 날짜와 다르다(월·일이 뒤바뀐 형식 등)
    alarm_id = event.attrs.get("alarm_id")
    if alarm_id and not ALARM_ID.fullmatch(alarm_id):
        found.append("bad_format:alarm_id")
    if rule.event_type in (EventType.FUNCTION_RUN, EventType.FUNCTION_END) and event.function == PROCESS_WORD:
        found.append("process_as_function")  # 공정 규칙이 놓친 공정 줄을 일반 함수 규칙이 받았다
    return found


def _parts(template: str) -> List[str]:
    """템플릿을 <*> 자리로 나눈 고정 글자 조각. 연속 공백은 하나로 본다."""
    return " ".join(template.split()).split("<*>")


def _generic(parts: List[str]) -> bool:
    """<*> 말고는 공백뿐인 템플릿. 아무 줄에나 맞는다."""
    return len(parts) > 1 and not "".join(parts).strip()


def _fits(parts: List[str], message: str) -> bool:
    return _slots(parts, message) is not None


def _slots(parts: List[str], message: str) -> Optional[List[str]]:
    """메시지가 템플릿 모양이면 <*> 자리마다 든 값을, 아니면 None을 돌려준다. <*>는 빈칸을 포함한 아무 글자다(RCV 줄의 빈 By: 값 등).

    정규식으로 바꾸면 <*>가 많을 때 되짚기가 폭주할 수 있어, 앞에서부터 조각을 차례로 찾는다.
    """
    text = " ".join(message.split())
    if len(parts) == 1:
        return [] if text == parts[0] else None
    head, *middle, tail = parts
    if not text.startswith(head):
        return None
    pos, values = len(head), []
    for part in middle:
        found = text.find(part, pos)
        if found < 0:
            return None
        values.append(text[pos:found])
        pos = found + len(part)
    end = len(text) - len(tail)
    return values + [text[pos:end]] if end >= pos and text.endswith(tail) else None


def _slot_words(values: List[str], found: "re.Match[str]") -> Tuple[Tuple[int, Tuple[str, ...]], ...]:
    """이름 없는 <*> 자리마다 (자리 번호, 글자로만 된 단어들). 숫자·주소는 빠진다. 글자 단어가 없는 값은 남기지 않는다.

    이름 있는 그룹이 잡은 값과 같은 자리는 일부러 둔 필드라 뺀다(기본 프로파일의 ERROR : (?P<error>.+?) …).
    """
    named = {_bare(v) for v in found.groupdict().values() if v}
    named.update(_bare(found.string[start:end]) for start,end in named_spans(found))
    slots = []
    for i, value in enumerate(values):
        words = tuple(w for w in (t.strip(PUNCT) for t in value.split()) if WORD.fullmatch(w))
        if words and _bare(value) not in named:
            slots.append((i, words))
    return tuple(slots)


def _bare(value: str) -> str:
    return " ".join(value.split()).strip(PUNCT)


def _summarize(log_profile: LogTypeProfile, results) -> LogTypeReport:
    lines: List[_Line] = []
    timing = {rule.id: [0.0, 0.0] for rule in log_profile.rules}
    failed = {}
    for source_file, value, error in results:
        if error:
            failed[source_file] = error
            continue
        file_lines, file_timing = value
        lines += file_lines
        for rule_id, (total_ms, slowest_ms) in file_timing.items():
            timing[rule_id] = [timing[rule_id][0] + total_ms, max(timing[rule_id][1], slowest_ms)]

    hits, near, could = defaultdict(list), defaultdict(list), defaultdict(list)
    unmatched, unmatched_examples = Counter(), defaultdict(list)
    for line in lines:
        if line.rule_id is not None:
            hits[line.rule_id].append(line)
            for rule_id in line.also:  # 앞 규칙(line.rule_id)이 가져갔지만 이 규칙도 읽을 수 있었던 줄
                could[rule_id].append(line)
            continue
        if line.near_miss:
            near[line.near_miss].append(line)
        for reason in line.problems:
            unmatched[reason] += 1
            if len(unmatched_examples[reason]) < EXAMPLES:
                unmatched_examples[reason].append(_example(line))

    passed = [line for line in lines if line.rule_id is not None and not line.problems]
    alarms = Counter(line.alarm for line in passed if line.alarm)
    acts = Counter({(pm, i): n for (kind, pm, i), n in alarms.items() if kind == EventType.ALARM_ACT.value})
    clrs = Counter({(pm, i): n for (kind, pm, i), n in alarms.items() if kind == EventType.ALARM_CLR.value})
    total = len(lines)
    return LogTypeReport(
        log_type=log_profile.log_type,
        files=len(results),
        failed_files=failed,
        total=total,
        passed=len(passed),
        info=sum(1 for line in passed if line.event_type is EventType.INFO),
        rate=round(len(passed) / total, 4) if total else 0.0,
        verdict="all" if total and len(passed) == total and not failed else "partial" if passed else "none",
        unmatched=dict(unmatched),
        unmatched_examples=dict(unmatched_examples),
        event_counts=dict(Counter(line.event_type.value for line in passed)),
        alarm_unpaired={"act_without_clr": sum((acts - clrs).values()), "clr_without_act": sum((clrs - acts).values())}
        if alarms else {},
        continued=sum(line.continued for line in lines),
        continued_examples=[LineExample(source_file=line.source_file, line_no=line.line_no + 1, message=line.glued)
                            for line in lines if line.continued][:EXAMPLES],
        ts_examples=list(dict.fromkeys(line.ts_raw for line in lines if line.ts_raw))[:EXAMPLES],
        rules=[
            _rule_report(rule, hits[rule.id], near[rule.id], [] if hits[rule.id] else _shadowed(could[rule.id], hits), timing[rule.id])
            for rule in log_profile.rules
        ],
        open_file_patterns=_open_patterns(log_profile),
    )


def _shadowed(could: List[_Line], hits: Dict[str, List[_Line]]) -> List[_Line]:
    """걸린 줄이 0인 규칙을 앞 규칙이 가렸는지 본다. could는 앞 규칙들이 가져갔지만 이 규칙도 읽을 수 있었던 줄이다.

    앞 규칙이 이 규칙이 못 읽는 줄도 가져갔으면 앞 규칙이 더 일반적이라 이 규칙을 가린 것이다(process_end 뒤의
    process_end_aborted). 앞 규칙의 줄을 이 규칙이 모두 읽을 수 있으면 앞 규칙이 더 구체적인 의도한 순서다
    (process_run 뒤의 function_run, ABORTED만 있는 샘플에서 process_end_aborted 뒤의 process_end).
    shortcut: 샘플에 두 규칙을 가를 줄이 없으면(ABORTED만 있는데 process_end가 앞) 잘못된 순서도 찾지 못한다. 전체 검증에서 섞인 줄이 나오면 찾는다.
    """
    readable = Counter(line.rule_id for line in could)
    return [line for line in could if readable[line.rule_id] < len(hits[line.rule_id])]


def _rule_report(rule: MessageRule, hits: List[_Line], near: List[_Line], shadowed: List[_Line], timing: List[float]) -> RuleReport:
    """shadowed: 앞 규칙에 가려져 걸린 줄이 0인 규칙에서, 앞 규칙이 가져갔지만 이 규칙도 읽을 수 있었던 줄(_shadowed)."""
    problems = Counter(p for line in hits for p in line.problems)
    lumped = _lumped(hits)
    examples = ([_example(line) for line in hits if line.problems][:EXAMPLES] + [_example(line) for line in near[:EXAMPLES]]
                + [_example(line) for line in shadowed[:EXAMPLES]] + [_example(line) for line in lumped])
    review = (sorted(problems) + (["near_miss"] if near else []) + (["shadowed"] if shadowed else [])
              + (["broad_slot"] if lumped else []) + (["slow"] if timing[1] > SLOW_MS else []))
    return RuleReport(
        rule_id=rule.id,
        event_type=rule.event_type,
        hits=len(hits),
        passed=sum(1 for line in hits if not line.problems),
        problems=dict(problems),
        near_miss=len(near),
        shadowed_by=dict(Counter(line.rule_id for line in shadowed)),
        total_ms=round(timing[0], 3),
        slowest_ms=round(timing[1], 3),
        review=review,
        examples=examples,
    )


def _lumped(hits: List[_Line]) -> List[_Line]:
    """한 <*> 자리의 형태(_forms)가 2~BROAD_SHAPES종이고 그중 문장 형태가 있으면 형태마다 첫 줄을 돌려준다. 그런 자리가 없으면 빈 목록이다.

    판정은 바꾸지 않는다. 줄은 맞게 읽혔지만 서로 다른 이벤트(오류 종류)를 가를 수 없다는 검토 신호다.
    """
    by_slot = defaultdict(list)  # 자리 번호 → [(단어들, 줄)]
    for line in hits:
        for slot, words in line.slots:
            by_slot[slot].append((words, line))
    lumped = []
    for pairs in by_slot.values():
        forms = _forms({words for words, _ in pairs})
        first = {}  # 형태 → 그 형태의 첫 줄
        for words, line in pairs:
            first.setdefault(forms[words], line)
        if 2 <= len(first) <= BROAD_SHAPES and any(_is_sentence(form) for form in first):
            lumped += first.values()
    return list(dict.fromkeys(lumped))


def _forms(values) -> Dict[Tuple[str, ...], Tuple[str, ...]]:
    """값(단어들)마다 형태를 돌려준다. 길이가 같고 한 자리만 다른 값은 같은 형태이고, 다른 자리는 <*>가 된다.

    사용자 이름·대문자 이름처럼 글자로만 된 값이 몇 종이든 한 형태로 모인다(invalid user admin / invalid user oracle).
    한 단어만 다른 문장(Connection opened / closed)도 한 형태가 된다. 그런 값은 일부러 둔 변수일 수 있어서다.
    """
    parent = {v: v for v in values}

    def find(v):
        while parent[v] != v:
            parent[v] = parent[parent[v]]
            v = parent[v]
        return v

    buckets = defaultdict(list)  # (길이, 가린 자리, 나머지 단어) → 그 자리만 다른 값들
    for v in values:
        for i in range(len(v)):
            buckets[(len(v), i, v[:i] + v[i + 1 :])].append(v)
    for group in buckets.values():
        for other in group[1:]:
            parent[find(other)] = find(group[0])
    members = defaultdict(list)
    for v in values:
        members[find(v)].append(v)
    forms = {}
    for group in members.values():
        form = tuple(w if all(m[i] == w for m in group) else "<*>" for i, w in enumerate(group[0]))
        forms.update((v, form) for v in group)
    return forms


def _is_sentence(form: Tuple[str, ...]) -> bool:
    return len(form) >= SENTENCE_WORDS and sum(w != "<*>" for w in form) >= 2


def _example(line: _Line) -> LineExample:
    return LineExample(source_file=line.source_file, line_no=line.line_no, message=line.message)
