"""BE 2 진입 함수(-180): 저장 행 → 경량 이벤트 경로가 ParsedEvent 경로와 같은 결과를 낸다."""

import gc
from itertools import chain

from analysis.hierarchy import Segment, build_hierarchy
from analysis.incidents import build_incidents
from analysis.ordering import segments, stream_file
from analysis.pipeline import FIELDS, analyze, gc_paused, read_segments
from parsing.engine import parse_file
from storage import encode_json
from test_generator_labels import PROFILE, generate, run_files
from test_jobs_api import prepared, running  # noqa: F401  pytest fixture


def _row(e):
    """-252가 저장한 parsed_event 행을 FIELDS로 읽은 모양."""
    d = e.model_dump(mode="json")
    d["attrs_json"], d["params_json"] = encode_json(d["attrs"]), encode_json(d["params"])
    return {f: d[f] for f in FIELDS}


def test_light_path_matches_parsed_events(tmp_path):
    types = {t.log_type: t for t in PROFILE.log_types}
    for scenario in ("S1", "S2", "S5", "RS1"):
        run = generate(scenario, 1, 42, tmp_path / scenario, 0.15, 0.05)[0]
        files, parsed = [], {}
        for path, log_file, pm in run_files(run):
            file_id = f"{log_file.source_root}/{log_file.source_file}"
            files.append(stream_file(file_id, log_file, PROFILE))
            parsed[file_id], _ = parse_file(path, source_root=log_file.source_root, source_file=log_file.source_file,
                                            log_profile=types[log_file.log_type], profile_version="t", pm=pm)
        segs = [Segment(list(chain.from_iterable(parsed[f.file_id] for f in s)), True) for s in segments(files)]
        hierarchy = build_hierarchy(segs)
        expected = (hierarchy, build_incidents(segs, hierarchy, rules_version="r", alarm_observed=True))

        pages = {k: [[_row(e) for e in v[i:i + 7]] for i in range(0, len(v), 7)] for k, v in parsed.items()}
        light = read_segments(files, lambda file_id: iter(pages[file_id]), complete=lambda group: True)
        got = analyze(light, rules_version="r", alarm_observed=True)
        assert (got.hierarchy, got.incidents) == expected, scenario


def test_reads_rows_saved_by_event_ingest(prepared, tmp_path):
    """-252 실제 저장(JobContext) → event_batches(FIELDS) → 경량 경로 = ParsedEvent 경로."""
    from parsing.engine import read_incremental
    from parsing.runner import FileJob, FileResult
    from test_event_ingest import once, setup
    from test_jobs_api import call, file

    client, runtime, day, key, ctx = setup(prepared)
    types = {t.log_type: t for t in PROFILE.log_types}
    run = generate("S2", 1, 42, tmp_path, 0.15, 0.05)[0]
    files, parsed, ids = [], {}, {}
    module_logs = (x for x in run_files(run) if x[1].source_root == "Module1")  # 작업 설정 루트에 알람은 없다
    for n, (path, log, pm) in enumerate(module_logs, 1):
        read = read_incremental(path, log, log_profile=types[log.log_type], profile_version="synthetic-v1", pm=pm)
        call(client, ctx.put_file, file(n, source_root=log.source_root, source_file=log.source_file,
                                        log_type=log.log_type, size_bytes=log.size, mtime=log.mtime))
        call(client, ctx.persist_files, once(FileResult(FileJob(path, log, pm=pm), read)))
        file_id = f"{log.source_root}/{log.source_file}"
        files.append(stream_file(file_id, log, PROFILE))
        parsed[file_id], ids[file_id] = read.events, f"f{n}"
    segs = [Segment(list(chain.from_iterable(parsed[f.file_id] for f in s)), True) for s in segments(files)]
    hierarchy = build_hierarchy(segs)
    expected = (hierarchy, build_incidents(segs, hierarchy, rules_version="r", alarm_observed=True))

    light = read_segments(files, lambda file_id: ctx.event_batches(ids[file_id], fields=FIELDS),
                          complete=lambda group: True)
    got = analyze(light, rules_version="r", alarm_observed=True)
    assert got.hierarchy.executions and (got.hierarchy, got.incidents) == expected


def test_complete_is_decided_per_segment(tmp_path):
    run = generate("S1", 1, 42, tmp_path, 0.15, 0.05)[0]
    files = [stream_file(f"{f.source_root}/{f.source_file}", f, PROFILE) for _, f, _ in run_files(run)]
    last = max(files, key=lambda f: (f.date, f.hour or 0))
    segs = read_segments(files, lambda file_id: [], complete=lambda group: last not in group)
    assert [s.complete for s in segs] == [last not in g for g in segments(files)]


def test_gc_paused_restores_the_callers_setting():
    """겹쳐 불러도 마지막이 나갈 때만 되돌리고, 원래 꺼져 있었으면 켜지 않는다(-188)."""
    assert gc.isenabled()
    with gc_paused():
        with gc_paused():
            assert not gc.isenabled()
        assert not gc.isenabled()
    assert gc.isenabled()
    gc.disable()
    try:
        with gc_paused():
            pass
        assert not gc.isenabled()
    finally:
        gc.enable()
