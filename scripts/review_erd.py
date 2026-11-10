"""Exercise the ERD design, not the production repository implementation.

The SQLite schema is read from TABLE_DEFINITIONS.md, including all composite
foreign keys. Resolver/validator functions below are reference implementations
of QUERY_RULES.md; passing these tests does not mean the backend implements them.
Run: python scripts/review_erd.py [--benchmark-events 250000]
"""

import argparse
import json
import re
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCUMENT = (ROOT / "docs/architecture/TABLE_DEFINITIONS.md").read_text(encoding="utf-8")
TABLES = {}
UNIQUES = {}
for section in re.finditer(r"^## \d+\. `([a-z_]+)`[^\n]*\n([\s\S]*?)(?=^## |\Z)", DOCUMENT, re.M):
    TABLES[section[1]] = re.findall(
        r"^\| `([a-z0-9_]+)` \| (TEXT(?:\(JSON\))?|INTEGER|REAL) \| ([^|]+) \|", section[2], re.M
    )
    UNIQUES[section[1]] = [part.split(", ") for part in re.findall(r"UNIQUE\(([^)]+)\)", section[2])]

FKS = []
for line in DOCUMENT.split("### 13.1 복합 FK")[1].split("### 13.2")[0].splitlines():
    cells = [part.strip() for part in line.split("|")[1:-1]]
    if len(cells) != 3 or not cells[0].startswith("`"):
        continue
    parent = re.fullmatch(r"`([a-z_]+)\(([^)]+)\)`", cells[2])
    for child in re.findall(r"`([^`]+)`", cells[0]):
        for fields in re.findall(r"`([^`]+)`", cells[1]):
            FKS.append((child, fields.strip("()").split(", "), parent[1], parent[2].split(", ")))

INDEXES = []
for line in DOCUMENT.split("### 13.2 권장 인덱스")[1].split("### 13.3")[0].splitlines():
    cells = [part.strip() for part in line.split("|")[1:-1]]
    if len(cells) == 3 and cells[0].startswith("`"):
        INDEXES.append((cells[0].strip("`"), cells[1].strip("`()").split(", ")))


def quoted(names):
    return ",".join('"' + name + '"' for name in names)


def database(path=":memory:", without_rowid=False):
    db = sqlite3.connect(str(path))
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    for table, fields in TABLES.items():
        declarations = [
            '"' + name + '" ' + ("TEXT" if kind == "TEXT(JSON)" else kind)
            + (" NOT NULL" if "필수" in flags else "")
            for name, kind, flags in fields
        ]
        declarations.append("PRIMARY KEY (" + quoted([name for name, _, flags in fields if "PK" in flags]) + ")")
        for unique in UNIQUES[table]:
            declarations.append("UNIQUE (" + quoted(unique) + ")")
        for child, fields, parent, parent_fields in FKS:
            if child == table:
                declarations.append("FOREIGN KEY (" + quoted(fields) + ") REFERENCES " + parent
                                    + " (" + quoted(parent_fields) + ") ON UPDATE RESTRICT ON DELETE RESTRICT")
        composite = sum("PK" in flags for _, _, flags in TABLES[table]) > 1
        suffix = " WITHOUT ROWID" if without_rowid and composite else ""
        db.execute('CREATE TABLE "' + table + '" (' + ",".join(declarations) + ")" + suffix)
    for index, (table, fields) in enumerate(INDEXES):
        db.execute("CREATE INDEX review_idx_" + str(index) + " ON " + table + " (" + quoted(fields) + ")")
    return db


def insert(db, table, **overrides):
    values = {}
    for name, kind, flags in TABLES[table]:
        default = re.search(r"기본 `([^`]+)`", flags)
        values[name] = (0 if default[1] == "0" else default[1]) if default else (
            None if "선택" in flags else "{}" if kind == "TEXT(JSON)" else 0 if kind in ("INTEGER", "REAL") else name
        )
    values.update(overrides)
    db.execute("INSERT INTO " + table + " (" + quoted(values) + ") VALUES (" + ",".join("?" for _ in values) + ")", list(values.values()))


def fixture(db):
    for profile in ("demo-v1", "demo-v2"):
        insert(db, "parsing_profile", profile_version=profile,
               profile_json=json.dumps({"name": "demo", "version": int(profile[-1]), "status": "approved"}))
    for job, profile in (("j1", "demo-v1"), ("j2", "demo-v2")):
        insert(db, "analysis_job", job_id=job, profile_version=profile, module_id="mod-1", target_date="20261006", status="completed",
               progress=100, created_at="2026-10-26T00:00:00Z", started_at="2026-10-26T00:00:01Z", finished_at="2026-10-26T00:00:02Z")
        insert(db, "log_file", job_id=job, file_id="f", source_root="PM1", source_file="20261006/proc.log")
    for event, attrs, kind, ts in (
        ("run", {"lot": "L1"}, "process_run", "2026-10-06T23:59:59.5"),
        ("meta", {"recipe": "R1", "wafer": "W1"}, "info", "2026-10-06T23:59:59.500000"),
        ("end", {}, "process_end", "2026-10-07T00:00:00.000001"),
    ):
        insert(db, "parsed_event", job_id="j1", event_id=event, file_id="f", attrs_json=json.dumps(attrs),
               event_type=kind, process_type="PROC" if kind != "info" else None, ts=ts, parse_status="ok")
    insert(db, "execution", job_id="j1", execution_id="p", execution_type="process", start_event_id="run",
           end_event_id="end", pairing_status="paired")
    db.execute("UPDATE parsed_event SET execution_id='p' WHERE job_id='j1'")
    insert(db, "normal_baseline", baseline_id="b", profile_version="demo-v1", module_id="mod-1", recipe="R1",
           process_type="PROC", version=1)


TIME_KEY = "substr(ts,1,19)||'.'||substr(substr(ts,21)||'000000',1,6)"


def metadata(db, job, process):
    """Only canonical attributes in this process's boundaries/directly owned rows.

    Explicit metadata references for shared/ambiguous lines are a separate BE
    decision. Never scan a different process or silently alias wafer_id to wafer.
    """
    rows = db.execute("""SELECT e.attrs_json FROM parsed_event e JOIN execution x ON x.job_id=e.job_id
        WHERE x.job_id=? AND x.execution_id=? AND (e.execution_id=x.execution_id
        OR e.event_id=x.start_event_id OR e.event_id=x.end_event_id)""", (job, process))
    collected = {key: set() for key in ("lot", "pj", "recipe", "wafer", "slot")}
    for row in rows:
        for key, value in json.loads(row[0]).items():
            if key in collected and value not in (None, ""):
                collected[key].add(str(value))
    return {key: {"state": "missing" if not values else "known" if len(values) == 1 else "conflict",
                  "value": next(iter(values)) if len(values) == 1 else None} for key, values in collected.items()}


def validate_cohort(db, baseline, job, execution):
    row = db.execute("""SELECT b.module_id bmodule,b.profile_version bp,b.recipe,b.process_type,
        j.module_id,j.profile_version,j.status,x.execution_type,s.process_type observed_type
        FROM normal_baseline b JOIN analysis_job j JOIN execution x ON x.job_id=j.job_id
        LEFT JOIN parsed_event s ON s.job_id=x.job_id AND s.event_id=x.start_event_id
        WHERE b.baseline_id=? AND j.job_id=? AND x.execution_id=?""", (baseline, job, execution)).fetchone()
    if not row or row["status"] != "completed" or row["execution_type"] != "process":
        raise ValueError("not a completed process")
    recipe = metadata(db, job, execution)["recipe"]
    if (row["bmodule"], row["bp"], row["recipe"], row["process_type"]) != (
        row["module_id"], row["profile_version"], recipe["value"], row["observed_type"]
    ) or recipe["state"] != "known":
        raise ValueError("incompatible baseline cohort")


def validate_parent(db, job, execution, parent):
    visited = {execution}
    while parent is not None:
        if parent in visited:
            raise ValueError("parent cycle")
        visited.add(parent)
        row = db.execute("SELECT parent_execution_id FROM execution WHERE job_id=? AND execution_id=?", (job, parent)).fetchone()
        if row is None:
            raise ValueError("missing parent")
        parent = row[0]


def alarm_availability(root_issue, states):
    if root_issue or not states or any(state != "parsed" for state in states):
        return "unavailable_or_partial"
    return "available"


def delete_job(db, job):
    if db.execute("SELECT 1 FROM baseline_execution WHERE job_id=? LIMIT 1", (job,)).fetchone():
        raise ValueError("training job is retained")
    for table in ("ai_analysis", "incident_evidence", "incident", "event_link"):
        db.execute("DELETE FROM " + table + " WHERE job_id=?", (job,))
    db.execute("UPDATE parsed_event SET execution_id=NULL WHERE job_id=?", (job,))
    db.execute("UPDATE execution SET start_event_id=NULL,end_event_id=NULL,parent_execution_id=NULL WHERE job_id=?", (job,))
    for table in ("execution", "parsed_event", "log_file", "analysis_job"):
        db.execute("DELETE FROM " + table + " WHERE job_id=?", (job,))


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.db = database()
        self.addCleanup(self.db.close)
        fixture(self.db)

    def test_schema_and_actual_fk_count(self):
        self.assertEqual((len(TABLES), sum(map(len, TABLES.values())), len(FKS), len(INDEXES)), (12, 99, 19, 11))
        actual = sum(len({row[0] for row in self.db.execute("PRAGMA foreign_key_list(" + table + ")")}) for table in TABLES)
        self.assertEqual(actual, 19)
        self.assertEqual(list(self.db.execute("PRAGMA foreign_key_check")), [])

    def test_same_job_start_reference(self):
        with self.assertRaises(sqlite3.IntegrityError):
            insert(self.db, "execution", job_id="j2", execution_id="bad", start_event_id="run")

    def test_same_job_event_membership(self):
        with self.assertRaises(sqlite3.IntegrityError):
            insert(self.db, "parsed_event", job_id="j2", event_id="other", file_id="f", execution_id="p")

    def test_same_job_incident_evidence(self):
        insert(self.db, "incident", job_id="j2", incident_id="i")
        with self.assertRaises(sqlite3.IntegrityError):
            insert(self.db, "incident_evidence", job_id="j2", incident_id="i", event_id="run")

    def test_file_identity_unique(self):
        with self.assertRaises(sqlite3.IntegrityError):
            insert(self.db, "log_file", job_id="j1", file_id="another", source_root="PM1", source_file="20261006/proc.log")

    def test_raw_timestamp_equality_bug_and_fix(self):
        self.assertNotEqual("2026-10-06T23:59:59.5", "2026-10-06T23:59:59.500000")
        keys = self.db.execute("SELECT " + TIME_KEY + " FROM parsed_event WHERE event_id IN ('run','meta')").fetchall()
        self.assertEqual(keys[0][0], keys[1][0])
        self.assertEqual(self.db.execute("SELECT ts FROM parsed_event WHERE event_id='run'").fetchone()[0], "2026-10-06T23:59:59.5")

    def test_microseconds_and_midnight(self):
        count = self.db.execute("SELECT count(*) FROM parsed_event WHERE " + TIME_KEY + ">=? AND " + TIME_KEY + "<?",
                                ("2026-10-06T23:59:59.500000", "2026-10-07T00:00:00.000001")).fetchone()[0]
        self.assertEqual(count, 2)
        self.assertEqual(self.db.execute("SELECT " + TIME_KEY + " FROM parsed_event WHERE event_id='end'").fetchone()[0],
                         "2026-10-07T00:00:00.000001")

    def test_no_fraction_equals_zero_fraction(self):
        self.db.execute("UPDATE parsed_event SET ts='2026-10-06T23:59:59' WHERE event_id='run'")
        self.assertEqual(self.db.execute("SELECT " + TIME_KEY + " FROM parsed_event WHERE event_id='run'").fetchone()[0],
                         "2026-10-06T23:59:59.000000")

    def test_recipe_in_separate_info_row(self):
        self.assertNotIn("recipe", json.loads(self.db.execute("SELECT attrs_json FROM parsed_event WHERE event_id='run'").fetchone()[0]))
        self.assertEqual(metadata(self.db, "j1", "p")["recipe"], {"state": "known", "value": "R1"})
        validate_cohort(self.db, "b", "j1", "p")

    def test_conflicting_recipe_is_unknown(self):
        self.db.execute("UPDATE parsed_event SET attrs_json=? WHERE event_id='end'", ('{"recipe":"R2"}',))
        self.assertEqual(metadata(self.db, "j1", "p")["recipe"]["state"], "conflict")
        with self.assertRaises(ValueError):
            validate_cohort(self.db, "b", "j1", "p")

    def test_other_process_does_not_leak_metadata(self):
        insert(self.db, "execution", job_id="j1", execution_id="other", execution_type="process")
        insert(self.db, "parsed_event", job_id="j1", event_id="other-info", file_id="f", execution_id="other",
               attrs_json='{"recipe":"R2"}')
        self.assertEqual(metadata(self.db, "j1", "p")["recipe"]["value"], "R1")

    def test_missing_wafer_and_unagreed_alias_stay_missing(self):
        self.db.execute("UPDATE parsed_event SET attrs_json=? WHERE event_id='meta'", ('{"recipe":"R1","wafer_id":"W1"}',))
        self.assertEqual(metadata(self.db, "j1", "p")["wafer"]["state"], "missing")

    def test_baseline_profile_module_type_rejected(self):
        for column, value in (("profile_version", "demo-v2"), ("module_id", "mod-2"), ("process_type", "POST")):
            with self.subTest(column=column):
                previous = self.db.execute("SELECT " + column + " FROM normal_baseline WHERE baseline_id='b'").fetchone()[0]
                self.db.execute("UPDATE normal_baseline SET " + column + "=? WHERE baseline_id='b'", (value,))
                with self.assertRaises(ValueError):
                    validate_cohort(self.db, "b", "j1", "p")
                self.db.execute("UPDATE normal_baseline SET " + column + "=? WHERE baseline_id='b'", (previous,))

    def test_parent_cycle_needs_business_validation(self):
        insert(self.db, "execution", job_id="j1", execution_id="child", parent_execution_id="p")
        with self.assertRaises(ValueError):
            validate_parent(self.db, "j1", "p", "child")
        validate_parent(self.db, "j1", "child", "p")

    def test_alarm_failure_is_not_zero(self):
        self.assertEqual(alarm_availability("permission_denied", []), "unavailable_or_partial")
        self.assertEqual(alarm_availability(None, ["failed"]), "unavailable_or_partial")
        self.assertEqual(alarm_availability(None, ["parsed"]), "available")

    def test_training_job_delete_restricted(self):
        insert(self.db, "baseline_execution", baseline_id="b", job_id="j1", execution_id="p", included=1)
        with self.assertRaises(ValueError):
            delete_job(self.db, "j1")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("DELETE FROM execution WHERE job_id='j1'")

    def test_safe_delete_with_fk_enabled(self):
        insert(self.db, "execution", job_id="j1", execution_id="child", parent_execution_id="p")
        insert(self.db, "incident", job_id="j1", incident_id="i", execution_id="p")
        insert(self.db, "incident_evidence", job_id="j1", incident_id="i", event_id="run", role="trigger")
        insert(self.db, "ai_analysis", job_id="j1", analysis_id="a", incident_id="i")
        insert(self.db, "event_link", job_id="j1", from_event_id="run", to_event_id="end", link_type="call")
        delete_job(self.db, "j1")
        self.assertEqual(self.db.execute("SELECT count(*) FROM analysis_job WHERE job_id='j1'").fetchone()[0], 0)
        self.assertEqual(list(self.db.execute("PRAGMA foreign_key_check")), [])


def benchmark(count, without_rowid=False):
    # Synthetic density and messages: no equipment files and no DB left behind.
    scratch = (ROOT / ".codex-build/erd-review").resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="benchmark-", dir=scratch) as folder:
        Path(folder).resolve().relative_to(scratch)  # Contain automatic recursive cleanup.
        path = Path(folder) / "review.sqlite"
        db = database(path, without_rowid=without_rowid)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
        fixture(db)
        db.execute("UPDATE log_file SET size_bytes=?,read_offset=?,line_count=? WHERE job_id='j1' AND file_id='f'",
                   ((count + 3) * 180, (count + 3) * 180, count + 3))
        db.commit()
        columns = [name for name, _, _ in TABLES["parsed_event"]]
        template = dict(db.execute("SELECT * FROM parsed_event WHERE event_id='meta'").fetchone())
        template.update(message="synthetic parameter observation " + "x" * 80, params_json='[{"name":"pressure","value":1,"unit":"Pa","kind":"unknown"}]')
        statement = "INSERT INTO parsed_event (" + quoted(columns) + ") VALUES (" + ",".join("?" for _ in columns) + ")"
        started = time.perf_counter()
        for offset in range(0, count, 5000):
            batch = []
            for number in range(offset, min(offset + 5000, count)):
                row = dict(template, event_id="PM1/20261006/proc.log:" + str(number + 4), byte_offset=(number + 3) * 180,
                           ts="2026-10-06T23:" + f"{number // 60000 % 60:02}:{number // 1000 % 60:02}.{number % 1000:03}")
                batch.append(tuple(row[column] for column in columns))
            db.executemany(statement, batch)
            db.commit()
        elapsed = time.perf_counter() - started
        query = "SELECT event_id,ts,message FROM parsed_event WHERE job_id=? AND execution_id=? AND ts>=? AND ts<? ORDER BY ts,file_id,byte_offset LIMIT 200"
        arguments = ("j1", "p", "2026-10-06T23:01:00", "2026-10-06T23:01:01")
        samples = []
        for _ in range(7):
            started = time.perf_counter()
            db.execute(query, arguments).fetchall()
            samples.append((time.perf_counter() - started) * 1000)
        plan = [row[3] for row in db.execute("EXPLAIN QUERY PLAN " + query, arguments)]
        exact_query = "SELECT event_id,ts,message FROM parsed_event WHERE job_id=? AND execution_id=? AND ts>=? AND ts<? AND " + TIME_KEY + ">=? AND " + TIME_KEY + "<? ORDER BY " + TIME_KEY + ",file_id,byte_offset,event_id LIMIT 200"
        exact_arguments = arguments + ("2026-10-06T23:01:00.500000", "2026-10-06T23:01:01.000000")
        exact_samples = []
        for _ in range(7):
            started = time.perf_counter()
            db.execute(exact_query, exact_arguments).fetchall()
            exact_samples.append((time.perf_counter() - started) * 1000)
        exact_plan = [row[3] for row in db.execute("EXPLAIN QUERY PLAN " + exact_query, exact_arguments)]
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        size = path.stat().st_size
        result = {"events": count, "insert_seconds": round(elapsed, 3), "rows_per_second": round(count / elapsed),
                  "database_mib": round(size / 1024**2, 2), "query_median_ms": round(sorted(samples)[len(samples) // 2], 3),
                  "query_plan": plan, "foreign_keys": True, "journal_mode": "WAL", "synchronous": "NORMAL",
                  "exact_time_query_median_ms": round(sorted(exact_samples)[len(exact_samples) // 2], 3),
                  "exact_time_query_plan": exact_plan,
                  "composite_primary_key_without_rowid": without_rowid,
                  "scope": "synthetic event storage only; not full parser/pairing/baseline/UI performance"}
        db.close()
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark-events", type=int, default=0)
    parser.add_argument("--without-rowid", action="store_true", help="benchmark composite-PK tables WITHOUT ROWID")
    options = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ReviewTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    summary = {"tests_run": result.testsRun, "schema": {"tables": len(TABLES), "columns": 99, "foreign_keys": len(FKS)},
               "sqlite_version": sqlite3.sqlite_version, "production_backend_integrated": False}
    if options.benchmark_events:
        if options.benchmark_events < 1000:
            parser.error("benchmark requires at least 1000 events")
        summary["benchmark"] = benchmark(options.benchmark_events, options.without_rowid)
    destination = ROOT / ".codex-build/erd-review"
    destination.mkdir(parents=True, exist_ok=True)
    filename = "RESULT_WITHOUT_ROWID.json" if options.without_rowid else "RESULT.json"
    (destination / filename).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
