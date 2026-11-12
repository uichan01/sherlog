import gc
import json
import multiprocessing
import os
import shutil
import time
import weakref
from pathlib import Path

import pytest

from parsing import runner
from parsing.catalog import list_files, root_dir
from parsing.engine import FileTooLarge, read_incremental
from parsing.models import LogFile
from parsing.profile import ParsingProfile
from parsing.runner import FileJob, parse_files

REPO = Path(__file__).resolve().parents[2]
PROFILE_PATH = REPO / "backend" / "parsing" / "profiles" / "dummy_etch.json"
PROFILE = ParsingProfile.model_validate_json(PROFILE_PATH.read_text(encoding="utf-8"))
DAY = REPO / "dummy_logs" / "dummy_logs_error" / "20261006"
TEMPLATE = str(REPO / "dummy_logs" / "dummy_logs_error" / "{날짜}")
HEAD = b"[2026/10/06 18:03:58.821][Module1] (  408-I-Func_code.cpp      ) "


def dummy_jobs():
    return [FileJob(root_dir(TEMPLATE) / f.source_file, f, pm="Module1") for f in list_files(TEMPLATE, "20261006", PROFILE, "Module1")]


def job(path):
    log_file = LogFile(source_root="Module1", source_file=f"20261006/{path.name}", date="20261006", hour=10, log_type="submodule", size=0, mtime=0)
    return FileJob(path, log_file, pm="Module1")


def copied(tmp_path, name):
    shutil.copy(DAY / name, tmp_path / name)
    return job(tmp_path / name)


def runaway(tmp_path):
    """맨 앞에 폭주 규칙을 넣은 프로파일과, 그 규칙이 끝나지 않는 파일."""
    data = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    submodule = next(t for t in data["log_types"] if t["log_type"] == "submodule")
    # (a+)+$는 a가 길게 이어지다 b로 끝나는 줄에서 지수 시간이 걸린다
    submodule["rules"].insert(0, {"id": "slow", "regex": "^(a+)+$", "template": "<*>", "event_type": "info"})
    bad = tmp_path / "Submodule99_10.log"
    bad.write_bytes(HEAD + b"a" * 40 + b"b\r\n")
    return ParsingProfile.model_validate(data), job(bad)


def by_path(results):
    return {r.job.path: r for r in results}


def test_parallel_results_match_sequential_reads():
    jobs = dummy_jobs()
    results = by_path(parse_files(jobs, PROFILE, workers=2))
    by_type = {t.log_type: t for t in PROFILE.log_types}
    assert len(results) == len(jobs)  # 파일마다 정확히 한 번
    for job in jobs:
        result = results[job.path]
        assert result.error is None
        sequential = read_incremental(
            job.path, job.log_file, log_profile=by_type[job.log_file.log_type], profile_version=PROFILE.version_id, pm="Module1"
        )
        assert result.read.events == sequential.events and result.read.state == sequential.state


def test_runaway_regex_fails_only_its_file(tmp_path):
    profile, bad = runaway(tmp_path)
    jobs = [bad, copied(tmp_path, "Submodule13_18.log"), copied(tmp_path, "Submodule10_16.log")]
    started = time.monotonic()
    results = by_path(parse_files(jobs, profile, workers=2, timeout_s=3))
    assert time.monotonic() - started < 60
    assert results[bad.path].error == "timeout"
    assert all(results[j.path].error is None and results[j.path].read.events for j in jobs[1:])


def test_unreadable_file_is_reported_and_others_continue(tmp_path):
    good = copied(tmp_path, "Submodule13_18.log")
    missing = job(tmp_path / "Submodule1_99.log")
    results = by_path(parse_files([missing, good], PROFILE))
    assert results[missing.path].read is None and results[missing.path].error.startswith("FileNotFoundError")
    assert results[good.path].error is None and results[good.path].read.events


def test_file_of_unknown_type_is_reported_without_reading(tmp_path):
    # 이름 규칙에 안 맞는 파일은 읽을 규칙이 없다. 빼지 않고 실패로 알려야 BE가 "못 읽은 파일"로 남긴다
    good = copied(tmp_path, "Submodule13_18.log")
    stray = job(tmp_path / "Submodule13_18_1.log")._replace(log_file=good.log_file.model_copy(update={"log_type": None}))
    results = by_path(parse_files([stray, good], PROFILE))
    assert (results[stray.path].read, results[stray.path].error) == (None, "unknown_log_type")
    assert results[good.path].error is None and results[good.path].read.events


def test_slow_consumer_does_not_pile_up_results(monkeypatch):
    started = []
    original = runner._Worker.start

    def recording(self, fn, job, kwargs, timeout_s):
        started.append(job)
        original(self, fn, job, kwargs, timeout_s)

    monkeypatch.setattr(runner._Worker, "start", recording)
    results = parse_files(dummy_jobs(), PROFILE, workers=2)
    first = weakref.ref(next(results).read.events[0])
    assert len(started) == 2  # 작업자마다 한 파일씩만 맡긴다
    for _ in range(3):
        next(results)
    gc.collect()
    assert first() is None  # 내보낸 결과를 runner가 붙잡고 있지 않다
    results.close()


def test_previous_payload_is_released_before_next_pipe_decode(monkeypatch):
    original = runner._Worker.__init__
    prior = []
    def initialize(self, *args, **kwargs):
        original(self, *args, **kwargs)
        connection = self.conn
        class CheckedPipe:
            def __getattr__(self, name):
                return getattr(connection, name)
            def recv(self):
                gc.collect()
                assert all(ref() is None for ref in prior)
                value, error, transient = connection.recv()
                if value is not None and value.events:
                    prior.append(weakref.ref(value.events[0]))
                return value, error, transient
        self.conn = CheckedPipe()
    monkeypatch.setattr(runner._Worker, '__init__', initialize)
    results = parse_files(dummy_jobs()[:3], PROFILE, workers=1)
    for _ in range(3):
        result = next(results)
        del result
    results.close()


def test_closing_early_stops_busy_workers(tmp_path):
    profile, bad = runaway(tmp_path)
    good = copied(tmp_path, "Submodule13_18.log")
    results = parse_files([bad, good], profile, workers=2, timeout_s=60)
    assert next(results).job == good  # bad는 아직 돌고 있다
    results.close()  # 호출하는 쪽이 중간에 그만둔다
    for child in multiprocessing.active_children():
        child.join(timeout=10)
    assert not multiprocessing.active_children()


def exit_if(code=None, value=None):
    if code is not None:
        os._exit(code)  # 작업자 프로세스를 그 자리에서 끝낸다
    return value


def flaky(counter, fail_times, kind):
    """부를 때마다 counter 파일에 한 줄 남기고, 처음 fail_times번은 kind대로 실패한다."""
    with open(counter, "a", encoding="utf-8") as f:
        f.write("call\n")
    calls = len(Path(counter).read_text(encoding="utf-8").splitlines())
    if calls <= fail_times:
        if kind == "crash":
            os._exit(3)
        raise {"PermissionError": PermissionError, "FileNotFoundError": FileNotFoundError, "ValueError": ValueError,
               "FileTooLarge": FileTooLarge}[kind](kind)
    return calls


@pytest.mark.parametrize("kind, fail_times, attempts, ok", [
    ("PermissionError", 1, 2, True),     # 설비가 쓰는 중이라 잠깐 잠긴 파일: 한 번 더 읽어 성공
    ("PermissionError", 9, 2, False),    # 계속 잠김: 두 번 해 보고 실패 하나
    ("crash", 1, 2, True),               # 작업자 비정상 종료도 새 작업자로 한 번 더
    ("FileNotFoundError", 9, 1, False),  # 없는 파일은 다시 해도 없다
    ("ValueError", 9, 1, False),         # 규칙·코드 문제는 다시 해도 같다
    ("FileTooLarge", 9, 1, False),       # 비정상으로 큰 파일은 다시 읽어도 크다(-260)
])
def test_only_transient_failures_are_retried_once(tmp_path, monkeypatch, kind, fail_times, attempts, ok):
    monkeypatch.setattr(runner, "RETRY_DELAY_S", 0)
    counter = tmp_path / "calls"
    items = [("flaky", {"counter": str(counter), "fail_times": fail_times, "kind": kind}), ("other", {"value": 7})]
    results = {job: (value, error) for job, value, error in runner.run_jobs(items, flaky_or_value, workers=1)}
    assert results["other"] == (7, None)  # 다른 파일은 그대로 한 번
    assert len(results) == 2 and len(counter.read_text(encoding="utf-8").splitlines()) == attempts
    assert (results["flaky"][1] is None) == ok, results["flaky"]
    if kind == "FileTooLarge":
        assert results["flaky"][1] == "too_large"  # 다른 실패와 구분된다. BE가 그 파일만 뺀다(-513)


def flaky_or_value(value=None, **kwargs):
    return value if not kwargs else flaky(**kwargs)


def test_worker_crash_fails_only_its_job():
    results = {job: (value, error) for job, value, error in runner.run_jobs([("crash", {"code": 3}), ("after", {"value": 1})], exit_if, workers=1)}
    assert results == {"crash": (None, "작업자가 비정상 종료했다"), "after": (1, None)}  # 다음 job은 새 작업자가 받는다


def test_slow_consumer_gets_every_result_one_at_a_time(monkeypatch):
    received = []
    original = multiprocessing.connection._ConnectionBase.recv

    def counting(self):
        received.append(original(self))
        return received[-1]

    monkeypatch.setattr(multiprocessing.connection._ConnectionBase, "recv", counting)  # 부모 쪽만 바뀐다
    results = runner.run_jobs([(i, {"value": i}) for i in range(6)], exit_if, workers=3, timeout_s=1)
    got = [next(results)]
    time.sleep(2)  # 시간 제한보다 오래 붙잡는다. 그사이 다른 작업자의 결과는 파이프에 와 있다
    for result in results:
        assert len(received) == len(got) + 1  # 내보낼 것만 받는다
        got.append(result)
    assert sorted(got) == [(i, i, None) for i in range(6)]  # 와 있던 결과를 timeout으로 버리지 않았다
