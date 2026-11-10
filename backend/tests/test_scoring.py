import csv

import pytest

from parsing.profile import ParsingProfile
from parsing.scoring import score_file, score_templates


def metrics(score):
    return {k: round(v, 4) for k, v in score.model_dump().items() if isinstance(v, float)}


def test_perfect_parse_scores_one():
    score = score_templates(["A <*>", "A <*>", "B"], ["A <*>", "A <*>", "B"])
    assert set(metrics(score).values()) == {1.0}
    assert (score.lines, score.matched, score.truth_templates, score.predicted_templates) == (3, 3, 2, 2)


def test_merged_groups_score_zero():
    # 정답 두 묶음을 한 템플릿으로 합치면 어느 묶음도 맞지 않다
    score = score_templates(["A", "A", "B"], ["X", "X", "X"])
    assert metrics(score) == dict.fromkeys(metrics(score), 0.0)


def test_split_group_follows_the_official_definitions():
    # A를 둘로 나눴다. GA는 B만 맞고(1/3), PA는 문자열이 같은 두 줄, FTA는 공식 코드처럼 묶음이 다 모였는지 보지 않아 A도 맞다
    score = score_templates(["A", "A", "B"], ["A", "A2", "B"])
    assert metrics(score) == {
        "ga": round(1 / 3, 4), "pga": round(1 / 3, 4), "rga": 0.5, "fga": 0.4,
        "pa": round(2 / 3, 4), "pta": round(2 / 3, 4), "rta": 1.0, "fta": 0.8,
    }


def test_right_groups_with_wrong_strings_pass_ga_only():
    score = score_templates(["A <*>", "A <*>"], ["A <*> <*>", "A <*> <*>"])
    assert (score.ga, score.fga, score.pa, score.fta) == (1.0, 1.0, 0.0, 0.0)


def test_unmatched_lines_never_count():
    # 안 걸린 줄은 줄마다 따로인 예측이다. 정답이 한 줄짜리 묶음이어도 우연히 맞지 않는다
    score = score_templates(["A", "B"], [None, None])
    assert metrics(score) == dict.fromkeys(metrics(score), 0.0)
    assert (score.matched, score.predicted_templates) == (0, 2)


def test_lengths_must_match():
    with pytest.raises(ValueError):
        score_templates(["A"], ["A", "B"])


PROFILE = {
    "name": "public_test", "version": 1, "status": "draft", "source": "manual",
    "log_types": [{
        "log_type": "proxy",
        "file_patterns": [r"^proxy_2k\.log$"],
        # 연도 없는 시각은 1900년으로 읽힌다. 채점은 걸린 규칙만 보므로 상관없다
        "header": {"regex": r"^\[(?P<ts>\d{2}\.\d{2} \d{2}:\d{2}:\d{2})\] (?P<submodule>\S+) - ", "ts_format": "%m.%d %H:%M:%S"},
        "rules": [
            {"id": "open", "regex": r"^\S+ open through proxy \S+ HTTPS$", "template": "<*> open through proxy <*> HTTPS",
             "event_type": "info"},
            {"id": "close", "regex": r"^\S+ close, \d+ bytes sent, \d+ bytes received, lifetime \S+$",
             "template": "<*> close, <*> bytes sent, <*> bytes received, lifetime <*>", "event_type": "info"},
        ],
    }],
}
LINES = [
    ("[10.30 16:49:06] app.exe - host.example:5070 open through proxy host.example:5070 HTTPS", "<*> open through proxy <*> HTTPS"),
    ("[10.30 16:49:06] app.exe - host.example:5070 close, 0 bytes sent, 0 bytes received, lifetime 00:01",
     "<*> close, <*> bytes sent, <*> bytes received, lifetime <*>"),
    ("[10.30 16:49:07] app.exe - host.example:5070 open through proxy host.example:5070 HTTPS", "<*> open through proxy <*> HTTPS"),
    ("[10.30 16:49:08] app.exe - Could not connect to host.example:5070", "Could not connect to <*>"),
]


def test_file_is_scored_by_line_id(tmp_path):
    # Loghub 구조화 CSV처럼 LineId·EventTemplate 열을 둔다. 정답이 빈 줄은 공식 코드처럼 뺀다
    log, truth = tmp_path / "proxy_2k.log", tmp_path / "proxy_2k.log_structured_corrected.csv"
    log.write_text("".join(line + "\n" for line, _ in LINES), encoding="utf-8")
    with truth.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["LineId", "Content", "EventTemplate"])
        writer.writerows([i, line.split(" - ", 1)[1], template] for i, (line, template) in enumerate(LINES, 1))
        writer.writerow([len(LINES) + 1, "", ""])
    score = score_file(log, truth, ParsingProfile.model_validate(PROFILE), "proxy")
    # open·close는 맞게 묶였고, 마지막 줄은 규칙이 없어 틀린다
    assert (score.lines, score.matched, score.predicted_templates) == (4, 3, 3)
    assert metrics(score) == {
        "ga": 0.75, "pga": round(2 / 3, 4), "rga": round(2 / 3, 4), "fga": round(2 / 3, 4),
        "pa": 0.75, "pta": round(2 / 3, 4), "rta": round(2 / 3, 4), "fta": round(2 / 3, 4),
    }
    with pytest.raises(KeyError):
        score_file(log, truth, ParsingProfile.model_validate(PROFILE), "nope")
