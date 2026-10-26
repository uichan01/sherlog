"""공개 로그 데이터셋 채점(docs/architecture/DATA_ARCHITECTURE.md 10장, PUBLIC_LOG_DATASETS.md 3·5장).

프로파일로 읽은 줄마다 걸린 규칙의 템플릿을, 데이터셋의 줄별 정답 템플릿과 비교한다.
지표 정의는 loghub-2.0 평가 코드와 같다. 그 코드에는 라이선스가 없어 옮기지 않고 정의만 따라 다시 썼다.
- GA·FGA: benchmark/logparser/utils/evaluator.py의 get_accuracy
- PA: benchmark/evaluation/utils/PA_calculator.py의 calculate_parsing_accuracy(문자열이 똑같아야 맞다. 정규화 없음)
- FTA: benchmark/evaluation/utils/template_level_analysis.py의 evaluate_template_level
규칙에 안 걸린 줄은 줄마다 따로인 예측으로 보고, 어느 지표에서도 맞은 것으로 치지 않는다.

실행(backend에서): python -m parsing.scoring <로그 파일> <정답 CSV> <프로파일 JSON> <로그 종류>
"""

import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, Optional, Sequence

from pydantic import BaseModel, ConfigDict

from parsing.models import LogFile
from parsing.profile import LogTypeProfile, ParsingProfile
from parsing.runner import FileJob, run_jobs
from parsing.validator import check_file


class Score(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lines: int  # 정답이 있는 줄
    matched: int  # 그중 규칙에 걸린 줄
    truth_templates: int
    predicted_templates: int  # 안 걸린 줄은 하나씩 센다
    ga: float  # 정답 묶음과 똑같이 묶인 줄의 비율
    pga: float
    rga: float
    fga: float  # 맞게 묶은 묶음 수의 F1
    pa: float  # 템플릿 문자열까지 맞은 줄의 비율
    pta: float
    rta: float
    fta: float  # 템플릿 문자열까지 맞은 묶음 수의 F1


def _f1(precision: float, recall: float) -> float:
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def score_templates(truth: Sequence[str], predicted: Sequence[Optional[str]]) -> Score:
    """같은 줄 순서의 정답 템플릿과 예측 템플릿(규칙에 안 걸린 줄은 None)을 비교한다."""
    if len(truth) != len(predicted):
        raise ValueError(f"정답 {len(truth)}줄과 예측 {len(predicted)}줄의 수가 다르다")
    if not truth:
        raise ValueError("채점할 줄이 없다")
    keys = [p if p is not None else (None, i) for i, p in enumerate(predicted)]  # 안 걸린 줄은 줄마다 다른 예측
    truth_size, key_size = Counter(truth), Counter(keys)

    # GA: 한 정답 묶음의 줄이 모두 한 예측에 들고, 그 예측에 다른 줄이 없으면 맞게 묶은 것이다
    keys_of = defaultdict(set)
    for t, k in zip(truth, keys):
        keys_of[t].add(k)
    grouped_lines = grouped = 0
    for t, ks in keys_of.items():
        k = next(iter(ks))
        if len(ks) == 1 and isinstance(k, str) and key_size[k] == truth_size[t]:
            grouped_lines += truth_size[t]
            grouped += 1

    # FTA: 한 예측 묶음의 정답이 모두 그 예측 문자열과 같으면 맞은 템플릿이다(공식 코드처럼 묶음이 다 모였는지는 보지 않는다)
    truths_of = defaultdict(set)
    for t, k in zip(truth, keys):
        truths_of[k].add(t)
    exact = sum(1 for k, ts in truths_of.items() if isinstance(k, str) and ts == {k})

    pga, rga = grouped / len(key_size), grouped / len(truth_size)
    pta, rta = exact / len(key_size), exact / len(truth_size)
    return Score(
        lines=len(truth),
        matched=sum(1 for p in predicted if p is not None),
        truth_templates=len(truth_size),
        predicted_templates=len(key_size),
        ga=grouped_lines / len(truth),
        pga=pga,
        rga=rga,
        fga=_f1(pga, rga),
        pa=sum(1 for t, p in zip(truth, predicted) if p == t) / len(truth),
        pta=pta,
        rta=rta,
        fta=_f1(pta, rta),
    )


def read_truth(path: Path) -> Dict[int, str]:
    """Loghub 구조화 CSV(LineId, …, EventTemplate)에서 줄 번호 → 정답 템플릿. 정답이 빈 줄은 뺀다(공식 코드와 같다)."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {int(row["LineId"]): row["EventTemplate"] for row in csv.DictReader(f) if row["EventTemplate"]}


def predict(path: Path, log_profile: LogTypeProfile, profile_version: str, timeout_s: float = 30.0) -> Dict[int, str]:
    """로그 파일의 줄 번호 → 걸린 규칙의 템플릿. 안 걸린 줄은 넣지 않는다.

    검증기의 줄 판정을 작업자 하나에서 돌린다. LLM이 만든 정규식이 폭주해도 시간 제한으로 멈춘다.
    shortcut: 파일 하나의 줄 판정을 한 번에 받는다. 2k 파일은 2,000줄이라 괜찮다. Loghub-2.0 전체(파일당 수백만 줄)를 채점할 때는 나눠 받는다.
    """
    stat = path.stat()
    log_file = LogFile(source_root="public", source_file=path.name, date="19000101",  # 공개 로그는 파일 날짜가 없다
                       log_type=log_profile.log_type, size=stat.st_size, mtime=stat.st_mtime)
    kwargs = dict(path=path, log_file=log_file, log_profile=log_profile, profile_version=profile_version)
    ((_, value, error),) = run_jobs([(FileJob(path, log_file), kwargs)], check_file, workers=1, timeout_s=timeout_s)
    if error:
        raise RuntimeError(f"{path.name}을 읽지 못했다: {error}")
    template = {rule.id: rule.template for rule in log_profile.rules}
    return {line.line_no: template[line.rule_id] for line in value[0] if line.rule_id}


def score_file(log_path: Path, truth_path: Path, profile: ParsingProfile, log_type: str, timeout_s: float = 30.0) -> Score:
    by_type = {t.log_type: t for t in profile.log_types}
    if log_type not in by_type:
        raise KeyError(f"프로파일에 {log_type} 종류가 없다: {sorted(by_type)}")
    truth = read_truth(truth_path)
    predicted = predict(log_path, by_type[log_type], profile.version_id, timeout_s)
    ids = sorted(truth)
    return score_templates([truth[i] for i in ids], [predicted.get(i) for i in ids])


def main() -> None:
    parser = argparse.ArgumentParser(description="공개 로그 파일 하나를 프로파일로 읽어 GA·PA·FTA를 낸다")
    parser.add_argument("log", type=Path)
    parser.add_argument("truth", type=Path, help="Loghub 구조화 CSV(*_structured_corrected.csv)")
    parser.add_argument("profile", type=Path)
    parser.add_argument("log_type")
    args = parser.parse_args()
    profile = ParsingProfile.model_validate_json(args.profile.read_text(encoding="utf-8"))
    print(score_file(args.log, args.truth, profile, args.log_type).model_dump_json(indent=2))


if __name__ == "__main__":
    main()
