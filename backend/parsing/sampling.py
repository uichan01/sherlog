"""LLM 프로파일 제안용 샘플 고르기(docs/architecture/DATA_ARCHITECTURE.md 8장).

프로파일이 아직 없을 때 쓴다. 그래서 줄 머리와 가릴 값은 SEMES 로그 모양을 기준으로 찾는다.
- 모양: 줄 머리를 떼고 경로·숫자·LOT·웨이퍼 값을 가린 메시지. 같은 모양끼리 묶는다
- 크기: 줄 수가 아니라 토큰 예산(SAMPLE_TOKENS)으로 정한다. 사내 LLM 한도에서 출력·프롬프트 자리를 뺀 몫이다
- 고르는 순서: 모든 모양 1줄(드문 모양부터) → 모양이 가장 많이 들어간 이어진 구간 하나 → 모양마다 2줄까지 → 남는 예산은 무작위.
  무작위로 채우므로 흔한 모양일수록 많이 들어간다(빈도 비례). 예산에 못 들어간 모양은 다음 샘플로 따로 고른다
- LOT·웨이퍼 값은 글자 모양을 유지한 가명으로 바꾼다. 같은 값은 같은 가명이 된다
같은 입력과 시드면 같은 샘플이 나온다. LLM에는 줄 머리까지 포함한 줄을 보낸다(줄 머리 규칙도 LLM이 만든다).
"""

import random
import re
import string
from collections import Counter, defaultdict
from pathlib import Path
from typing import Callable, Collection, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from pydantic import BaseModel, ConfigDict

from parsing.engine import decode_line

HEADER = re.compile(r"^(?:\[[^\]]*\])+\s*(?:\([^)]*\)\s*)?")  # 줄 앞에 붙은 [..] 묶음과 그 뒤 (..) 하나
# A path occupies one whitespace-delimited token. Start only at its boundary:
# retrying at every character of a long non-path token makes large samples quadratic.
PATH = re.compile(r"(?<!\S)\S*[\\/]\S*")
NUMBER = re.compile(r"\d+")
# LOT·웨이퍼 값이 찍히는 자리. 여기서 찾은 값은 어느 줄에 나오든(LOT.슬롯 같은 토큰 안도) 가린다.
# shortcut: LOT는 Run PROCESS 줄에서만 찾는다. 실제 로그에서 다른 자리에만 찍히는 값이 보이면 자리를 더한다.
PRIVATE = (
    re.compile(r"\](?P<value>[^\s\[\]]+?)_PJ\d+@"),  # Run PROCESS [(@RMS@)]LOT_PJn@... LOT 안의 _도 허용한다(엔진의 lot과 같은 값)
    re.compile(r"wafer id : (?P<value>\S+)", re.IGNORECASE),
)

# 토큰 한도(8장). 호출 하나에 로그 종류 하나를 보낸다. 출력·프롬프트 몫은 AI가 프롬프트를 정하면 다시 맞춘다.
LLM_CONTEXT_TOKENS = 30_000  # 사내 vLLM. 입력과 출력을 합친 한도다
OUTPUT_TOKENS = 8_000  # 프로파일 JSON 출력 자리. 더미 submodule 규칙 30개가 약 2천 토큰이다
PROMPT_TOKENS = 4_000  # 지시문과 JSON Schema 자리. Schema는 약 1.1천 토큰이다
SAMPLE_TOKENS = LLM_CONTEXT_TOKENS - OUTPUT_TOKENS - PROMPT_TOKENS  # 샘플 줄에 쓰는 몫


def estimate_tokens(text: str) -> int:
    """UTF-8 바이트 ÷ 3(올림). 숫자·기호가 많은 로그는 영어 글보다 토큰이 많아 넉넉하게 잡는다."""
    # shortcut: 어림값이다. 사내 vLLM 토크나이저를 쓸 수 있으면 select_sample에 count_tokens로 넘긴다.
    return -(-len(text.encode("utf-8")) // 3)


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
    sampled: int  # 그중 샘플에 들어간 줄 수. 0이면 예산에 못 들어간 모양이다(only_shapes로 다음 샘플을 고른다)


class LogSample(BaseModel):
    """로그 종류 하나의 샘플. LLM 호출 한 번에 쓴다."""

    model_config = ConfigDict(extra="forbid")

    log_type: str
    seed: int
    total_lines: int  # 입력의 빈 줄이 아닌 줄 수(only_shapes를 주면 그 모양의 줄만)
    max_tokens: int  # 샘플 줄에 쓸 수 있던 토큰
    used_tokens: int  # 고른 줄의 토큰 합(count_tokens 기준)
    block: List[SampleLine]  # 이어진 구간. Run → Start → End 같은 앞뒤 관계를 보여 준다
    lines: List[SampleLine]  # 그 밖에 고른 줄. 파일·행 순
    shapes: List[ShapeCount]  # 많은 순


def select_sample(
    files: Iterable[Tuple[str, Path]],
    log_type: str,
    *,
    max_tokens: int = SAMPLE_TOKENS,
    count_tokens: Callable[[str], int] = estimate_tokens,
    only_shapes: Optional[Collection[str]] = None,
    block_lines: int = 25,
    per_shape: int = 2,
    seed: int = 0,
    encodings: Sequence[str] = ("utf-8", "cp949"),
) -> LogSample:
    """(source_file, 경로) 파일들에서 토큰 합이 max_tokens 이하가 되게 원본을 대표하는 줄을 고른다.

    순서: 모든 모양 1줄(드문 것부터) → 이어진 구간 → 모양마다 per_shape줄까지 → 남은 예산은 무작위(흔한 모양일수록 많이).
    예산에 못 들어간 모양은 shapes에서 sampled가 0이다. 그 모양만 only_shapes로 넘겨 다음 호출의 샘플을 고른다
    (이때는 이어진 구간을 넣지 않는다). count_tokens는 LLM 쪽 토크나이저가 있으면 바꿔 넘긴다.
    """
    rows = _read(files, list(encodings))
    hide = _private_pattern(rows)  # 가릴 값은 모양을 거르기 전 전체에서 찾는다
    shapes = [_shape(text, hide) for _, _, text in rows]
    if only_shapes is not None:
        keep = [i for i, s in enumerate(shapes) if s in only_shapes]
        rows, shapes = [rows[i] for i in keep], [shapes[i] for i in keep]
    groups: Dict[str, List[int]] = defaultdict(list)
    for i, shape in enumerate(shapes):
        groups[shape].append(i)

    cost = [count_tokens(text) for _, _, text in rows]  # 가명은 글자 수가 같아 원문으로 센다
    chosen: Set[int] = set()
    used = 0

    def take(i: int) -> bool:
        nonlocal used
        if i in chosen or used + cost[i] > max_tokens:
            return False
        chosen.add(i)
        used += cost[i]
        return True

    rng = random.Random(seed)
    rare_first = sorted(groups, key=lambda s: (len(groups[s]), s))

    def per_shape_round(want: int) -> None:
        for shape in rare_first:
            rest = [i for i in groups[shape] if i not in chosen]
            if rest and len(groups[shape]) - len(rest) < want:
                # 무작위로 고른 줄이 길어 안 들어가면 가장 짧은 줄로 모양만이라도 넣는다
                take(rng.choice(rest)) or take(min(rest, key=cost.__getitem__))

    per_shape_round(1)  # 예산이 빠듯해도 모든 모양이 먼저 들어가게 한다
    block: List[int] = []
    for i in [] if only_shapes is not None else _best_block(rows, shapes, block_lines):
        if i not in chosen and not take(i):  # 예산이 구간보다 작으면 앞부분만 넣는다
            break
        block.append(i)
    for want in range(2, per_shape + 1):
        per_shape_round(want)
    rest = [i for i in range(len(rows)) if i not in chosen]
    rng.shuffle(rest)
    for i in rest:
        take(i)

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
        max_tokens=max_tokens,
        used_tokens=used,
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
                text = text.lstrip("\ufeff")  # UTF-8 BOM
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
