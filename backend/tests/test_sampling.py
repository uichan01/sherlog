import re
from collections import Counter
from pathlib import Path

import pytest

from parsing.catalog import list_files, root_dir
from parsing.engine import parse_file
from parsing.profile import ParsingProfile
from parsing.sampling import PATH, SAMPLE_TOKENS, estimate_tokens, select_sample

REPO = Path(__file__).resolve().parents[2]
PROFILE = ParsingProfile.model_validate_json((REPO / "backend" / "parsing" / "profiles" / "dummy_etch.json").read_text(encoding="utf-8"))
TEMPLATE = str(REPO / "dummy_logs" / "dummy_logs_error" / "{날짜}")
ALARM = REPO / "dummy_logs" / "Alarm log format.txt"


@pytest.mark.parametrize('text', [
    'no path ' + 'A' * 4096,
    r'open C:\logs\20261113\alarm.log and /var/log/alarm.log',
    'prefix (folder/file.log), https://host/path and plain-token',
    'relative/file\tother\\file\nplain',
])
def test_path_masking_keeps_existing_token_boundaries(text):
    assert PATH.sub('<path>', text) == re.sub(r'\S*[\\/]\S*', '<path>', text)


def files_of(log_type):
    """더미 하루치에서 그 종류의 파일 전부. alarm은 형식 예시 파일."""
    if log_type == "alarm":
        return [(ALARM.name, ALARM)]
    return [(f.source_file, root_dir(TEMPLATE) / f.source_file) for f in list_files(TEMPLATE, "20261006", PROFILE, "Module1") if f.log_type == log_type]


def rule_hits(paths, log_type):
    log_profile = next(t for t in PROFILE.log_types if t.log_type == log_type)
    hits = Counter()
    for path in paths:
        hits.update(parse_file(path, source_root="x", source_file=path.name, log_profile=log_profile, profile_version="v")[1].rule_hits)
    return hits


@pytest.mark.parametrize("log_type", ["sequence", "submodule", "alarm"])
def test_sample_covers_every_shape_and_rule(log_type, tmp_path):
    files = files_of(log_type)
    sample = select_sample(files, log_type)
    picked = sample.block + sample.lines
    assert len({(l.source_file, l.line_no) for l in picked}) == len(picked)
    assert sample.used_tokens == sum(estimate_tokens(l.text) for l in picked) <= sample.max_tokens == SAMPLE_TOKENS
    assert all(s.sampled >= min(2, s.count) for s in sample.shapes)  # 모든 모양이 1~2줄씩 들어간다
    assert sum(s.count for s in sample.shapes) == sample.total_lines

    # 기본 프로파일의 규칙(템플릿 하나가 줄 모양 하나)으로도 확인한다: 입력에서 걸리는 규칙은 샘플에서도 걸린다.
    # 가명으로 바꾼 줄도 같은 규칙에 걸리므로 글자 모양이 유지된다.
    out = tmp_path / "sample.log"
    out.write_text("\n".join(l.text for l in picked) + "\n", encoding="utf-8")
    assert set(rule_hits([out], log_type)) == set(rule_hits([p for _, p in files], log_type))


def test_block_is_one_run_of_lines():
    sample = select_sample(files_of("submodule"), "submodule")
    block = sample.block
    assert len(block) == 25 and len({l.source_file for l in block}) == 1
    assert [l.line_no for l in block] == list(range(block[0].line_no, block[0].line_no + 25))


def test_size_is_a_token_budget_not_a_line_count():
    files = files_of("submodule")
    assert len(select_sample(files, "submodule").lines) > 200  # 짧은 줄이 많으면 예전 200줄보다 많이 들어간다
    small = select_sample(files, "submodule", max_tokens=3_000)
    assert small.used_tokens <= 3_000 and all(s.sampled for s in small.shapes)  # 빠듯해도 모양부터 넣는다
    one_each = select_sample(files, "submodule", max_tokens=50, count_tokens=lambda text: 1)  # LLM 토크나이저로 바꿔 셀 수 있다
    assert len(one_each.block + one_each.lines) == 50


def test_shapes_left_out_by_the_budget_can_be_sampled_next():
    files = files_of("submodule")
    first = select_sample(files, "submodule", max_tokens=600)
    missing = {s.shape for s in first.shapes if not s.sampled}
    assert missing
    covered = {s.shape for s in first.shapes if s.sampled}
    while missing:  # 남은 모양만으로 다음 호출의 샘플을 만든다
        nxt = select_sample(files, "submodule", max_tokens=600, only_shapes=missing)
        got = {s.shape for s in nxt.shapes if s.sampled}
        assert got and not nxt.block and nxt.used_tokens <= 600 and {s.shape for s in nxt.shapes} == missing
        covered |= got
        missing -= got
    assert covered == {s.shape for s in first.shapes}


def test_same_input_and_seed_give_same_sample():
    files = files_of("submodule")
    assert select_sample(files, "submodule") == select_sample(list(reversed(files)), "submodule")
    assert select_sample(files, "submodule", seed=1).lines != select_sample(files, "submodule").lines


def test_lot_and_wafer_values_do_not_leave():
    files = files_of("submodule")
    raw = "\n".join(p.read_text(encoding="utf-8") for _, p in files)
    originals = set(re.findall(r"\]([^\s\[\]]+?)_PJ\d+@", raw)) | set(re.findall(r"wafer id : (\S+)", raw))
    assert originals
    sample = select_sample(files, "submodule", max_tokens=10**9)  # 모든 줄을 넣어도 남지 않는다
    text = "\n".join(l.text + l.shape for l in sample.block + sample.lines) + "\n".join(s.shape for s in sample.shapes)
    assert not [v for v in originals if v in text]
    fake_lots = set(re.findall(r"\]([^\s\[\]_]+)_PJ\d+@", text))
    assert len(fake_lots) == len(set(re.findall(r"\]([^\s\[\]_]+)_PJ\d+@", raw)))  # 같은 값은 같은 가명, 다른 값은 다른 가명


def test_lot_with_underscore_does_not_leave(tmp_path):
    # 엔진은 LOT 안의 _까지 lot으로 읽는다. 가명 처리도 같은 값을 찾아야 실제 LOT가 샘플에 남지 않는다
    run = ("[FUNC_FNC_PROC] ===> Run PROCESS  [(@RMS@)]AB_12345_PJ2@261006182241/Module1/RUN/Process/Module1/Process"
           "/TEST/TEST_RCP_03.rcp AB_12345.A03 AB_12345 15 mode.")
    path = tmp_path / "FUNC_FNC_PROC_18.log"
    path.write_text(f"[2026/10/06 18:22:41.159][Module1] (  763-I-Func_code.cpp      ) {run}\r\n", encoding="utf-8")
    log_profile = next(t for t in PROFILE.log_types if t.log_type == "submodule")
    assert parse_file(path, source_root="x", source_file=path.name, log_profile=log_profile, profile_version="v")[0][0].attrs["lot"] == "AB_12345"
    sample = select_sample([(path.name, path)], "submodule", max_tokens=10**9)
    text = "\n".join(l.text + l.shape for l in sample.block + sample.lines) + "\n".join(s.shape for s in sample.shapes)
    assert "AB_12345" not in text and "_PJ2@" in text
