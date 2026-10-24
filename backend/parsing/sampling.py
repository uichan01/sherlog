"""LLM 프로파일 제안용 샘플 고르기(docs/architecture/DATA_ARCHITECTURE.md 8장).

프로파일이 아직 없을 때 쓴다. 그래서 줄 머리와 가릴 값은 SEMES 로그 모양을 기준으로 찾는다.
- 모양: 줄 머리를 떼고 경로·숫자·LOT·웨이퍼 값을 가린 메시지. 같은 모양끼리 묶는다
- 고르는 순서: 모양이 가장 많이 들어간 이어진 구간 하나 → 모양마다 2줄까지(드문 모양부터) → 남는 자리는 무작위.
  무작위로 채우므로 흔한 모양일수록 많이 들어간다(빈도 비례)
- LOT·웨이퍼 값은 글자 모양을 유지한 가명으로 바꾼다. 같은 값은 같은 가명이 된다
같은 입력과 시드면 같은 샘플이 나온다. LLM에는 줄 머리까지 포함한 줄을 보낸다(줄 머리 규칙도 LLM이 만든다).
"""

import random
import re
import string
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from pydantic import BaseModel, ConfigDict

from parsing.engine import decode_line

HEADER = re.compile(r"^(?:\[[^\]]*\])+\s*(?:\([^)]*\)\s*)?")  # 줄 앞에 붙은 [..] 묶음과 그 뒤 (..) 하나
PATH = re.compile(r"\S*[\\/]\S*")
NUMBER = re.compile(r"\d+")
# LOT·웨이퍼 값이 찍히는 자리. 여기서 찾은 값은 어느 줄에 나오든(LOT.슬롯 같은 토큰 안도) 가린다.
# shortcut: LOT는 Run PROCESS 줄에서만 찾는다. 실제 로그에서 다른 자리에만 찍히는 값이 보이면 자리를 더한다.
PRIVATE = (
    re.compile(r"\](?P<value>[^\s\[\]_]+)_PJ\d+@"),  # Run PROCESS [(@RMS@)]LOT_PJn@...
    re.compile(r"wafer id : (?P<value>\S+)", re.IGNORECASE),
)


class SampleLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_file: str
    line_no: int
    text: str  # 가명으로 바꾼 원문 줄(줄 머리 포함)
    shape: str


class ShapeCount(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shape: str
    count: int  # 입력 전체에서 이 모양인 줄 수
    sampled: int  # 그중 샘플에 들어간 줄 수


class LogSample(BaseModel):
    """로그 종류 하나의 샘플. LLM 호출 한 번에 쓴다."""

    model_config = ConfigDict(extra="forbid")

    log_type: str
    seed: int
    total_lines: int  # 입력의 빈 줄이 아닌 줄 수
    block: List[SampleLine]  # 이어진 구간. Run → Start → End 같은 앞뒤 관계를 보여 준다
    lines: List[SampleLine]  # 그 밖에 고른 줄. 파일·행 순
    shapes: List[ShapeCount]  # 많은 순


def select_sample(
    files: Iterable[Tuple[str, Path]],
    log_type: str,
    *,
    max_lines: int = 200,
    block_lines: int = 25,
    per_shape: int = 2,
    seed: int = 0,
    encodings: Sequence[str] = ("utf-8", "cp949"),
) -> LogSample:
    """(source_file, 경로) 파일들에서 max_lines 이하를 고른다.

    모양 수가 자리보다 많으면 드문 모양부터 넣는다. 흔한 모양은 이어진 구간에 들어갈 가능성이 크다.
    """
    rows = _read(files, list(encodings))
    hide = _private_pattern(rows)
    shapes = [_shape(text, hide) for _, _, text in rows]
    groups: Dict[str, List[int]] = defaultdict(list)
    for i, shape in enumerate(shapes):
        groups[shape].append(i)

    block = _best_block(rows, shapes, min(block_lines, max_lines))
    chosen: Set[int] = set(block)
    rng = random.Random(seed)
    rare_first = sorted(groups, key=lambda s: (len(groups[s]), s))
    for want in range(1, per_shape + 1):
        for shape in rare_first:
            rest = [i for i in groups[shape] if i not in chosen]
            if len(chosen) < max_lines and rest and len(groups[shape]) - len(rest) < want:
                chosen.add(rng.choice(rest))
    rest = [i for i in range(len(rows)) if i not in chosen]
    chosen.update(rng.sample(rest, min(max_lines - len(chosen), len(rest))))

    def line(i: int) -> SampleLine:
        source_file, line_no, text = rows[i]
        if hide:
            text = hide.sub(lambda m: _pseudonym(m.group(), seed), text)  # 값과 시드로만 정해져 같은 값은 같은 가명
        return SampleLine(source_file=source_file, line_no=line_no, text=text, shape=shapes[i])

    sampled = Counter(shapes[i] for i in chosen)
    return LogSample(
        log_type=log_type,
        seed=seed,
        total_lines=len(rows),
        block=[line(i) for i in block],
        lines=[line(i) for i in sorted(chosen - set(block))],
        shapes=[ShapeCount(shape=s, count=len(g), sampled=sampled[s]) for s, g in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))],
    )


def _read(files: Iterable[Tuple[str, Path]], encodings: List[str]) -> List[Tuple[str, int, str]]:
    rows = []
    for source_file, path in sorted(files):
        for line_no, raw in enumerate(path.read_bytes().split(b"\n"), 1):
            text = decode_line(raw.rstrip(b"\r"), encodings)[0]
            if line_no == 1:
                text = text.lstrip("﻿")  # UTF-8 BOM
            if text.strip():
                rows.append((source_file, line_no, text))
    return rows


def _private_pattern(rows) -> Optional["re.Pattern[str]"]:
    """입력에서 찾은 LOT·웨이퍼 값 모두에 맞는 정규식. 긴 값부터 맞춘다."""
    values = {m.group("value") for _, _, text in rows for rx in PRIVATE for m in rx.finditer(text)}
    values = sorted((v for v in values if any(c.isalnum() for c in v)), key=lambda v: (-len(v), v))
    return re.compile("|".join(map(re.escape, values))) if values else None


def _shape(text: str, hide) -> str:
    message = HEADER.sub("", text)
    if hide:
        message = hide.sub("<id>", message)
    return " ".join(NUMBER.sub("<n>", PATH.sub("<path>", message)).split())


def _best_block(rows, shapes: List[str], size: int) -> range:
    """한 파일 안에서 size줄 이하로 이어진, 모양 가짓수가 가장 많은 구간. 가짓수와 길이가 같으면 앞의 것."""
    best, best_score, counts, start = range(0), 0, Counter(), 0
    for end in range(len(rows)):
        if end and rows[end][0] != rows[end - 1][0]:  # 파일이 바뀌면 처음부터 센다
            counts.clear()
            start = end
        counts[shapes[end]] += 1
        if end - start + 1 > size:
            counts[shapes[start]] -= 1
            if not counts[shapes[start]]:
                del counts[shapes[start]]
            start += 1
        if (len(counts), end - start + 1) > (best_score, len(best)):  # 가짓수가 같으면 긴 구간
            best, best_score = range(start, end + 1), len(counts)
    return best


def _pseudonym(value: str, seed: int) -> str:
    """대문자·소문자·숫자를 같은 종류의 다른 글자로 바꾼다. 기호와 그 밖의 글자는 그대로 둔다."""
    rng = random.Random(f"{seed}:{value}")
    while True:
        fake = "".join(
            rng.choice(string.ascii_uppercase) if c.isupper()
            else rng.choice(string.ascii_lowercase) if c.islower()
            else rng.choice(string.digits) if c.isdigit()
            else c
            for c in value
        )
        if fake != value:
            return fake
