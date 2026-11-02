"""Execute the shipped SQLite DDL, independently compare it to the definition."""

import json
import re
import sqlite3
from collections import defaultdict
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from parsing.models import ParsedEvent
from parsing.profile import ParsingProfile


ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "backend/storage/schema.sql"
DEFINITION = ROOT / "docs/architecture/TABLE_DEFINITIONS.md"
NOW = "2026-10-26T00:00:00Z"
PROFILE = json.loads((ROOT / "backend/parsing/profiles/dummy_etch.json").read_text(encoding="utf-8"))
PROFILE["status"] = "approved"
PROFILE_ID = f"{PROFILE['name']}-v{PROFILE['version']}"


def insert(db, table, values):
    db.execute(
        f'INSERT INTO "{table}" (' + ",".join('"' + key + '"' for key in values)
        + ") VALUES (" + ",".join("?" for _ in values) + ")",
        tuple(values.values()),
    )


def job(job_id="j1", **changes):
    return dict(job_id=job_id, profile_version=PROFILE_ID, module_id="Module1", target_date="20261006",
                status="queued", config_json="{}", created_at=NOW, **changes)


def event(event_id="Module1/test.log:1", **changes):
    values = dict(job_id="j1", event_id=event_id, file_id="f1", byte_offset=0,
                  event_type="info", message="synthetic message", parse_status="ok")
    values.update(changes)
    return values


def execution(execution_id="x1", **changes):
    values = dict(job_id="j1", execution_id=execution_id, execution_type="process", ordinal=1,
                  pairing_status="range_cut")
    values.update(changes)
    return values


@pytest.fixture
def db():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    try:
        connection.executescript(SCHEMA.read_text(encoding="utf-8"))
        insert(connection, "parsing_profile", dict(profile_version=PROFILE_ID, profile_json=json.dumps(PROFILE)))
        for job_id in ("j1", "j2"):
            insert(connection, "analysis_job", job(job_id))
            insert(connection, "log_file", dict(job_id=job_id, file_id="f1", source_root="Module1",
                source_file="test.log", log_type="submodule", size_bytes=1000, mtime=0))
        insert(connection, "parsed_event", event())
        insert(connection, "parsed_event", event("Module1/test.log:2", byte_offset=100))
        insert(connection, "execution", execution())
        insert(connection, "normal_baseline", dict(baseline_id="b1", profile_version=PROFILE_ID,
            module_id="Module1", recipe="R1", process_type="PROC", version=1, metrics_json="{}"))
        insert(connection, "incident", dict(job_id="j1", incident_id="i1", execution_id="x1",
            candidate_type="error", metrics_json="{}"))
        connection.commit()
        yield connection
    finally:
        connection.close()


def definition():
    text = DEFINITION.read_text(encoding="utf-8")
    tables = {}
    unique = []
    for section in re.finditer(r"^## \d+\. `([a-z_]+)`[^\n]*\n([\s\S]*?)(?=^## |\Z)", text, re.M):
        tables[section[1]] = re.findall(
            r"^\| `([a-z0-9_]+)` \| (TEXT(?:\(JSON\))?|INTEGER|REAL) \| ([^|]+) \|", section[2], re.M)
        unique.extend((section[1], tuple(part.split(", "))) for part in re.findall(r"UNIQUE\(([^)]+)\)", section[2]))
    foreign_keys = []
    for line in text.split("### 13.1 복합 FK")[1].split("### 13.2")[0].splitlines():
        cells = [part.strip() for part in line.split("|")[1:-1]]
        if len(cells) != 3 or not cells[0].startswith("`"):
            continue
        parent = re.fullmatch(r"`([a-z_]+)\(([^)]+)\)`", cells[2])
        for child in re.findall(r"`([^`]+)`", cells[0]):
            for fields in re.findall(r"`([^`]+)`", cells[1]):
                foreign_keys.append((child, tuple(fields.strip("()").split(", ")), parent[1], tuple(parent[2].split(", "))))
    indexes = []
    for line in text.split("### 13.2 권장 인덱스")[1].split("### 13.3")[0].splitlines():
        cells = [part.strip() for part in line.split("|")[1:-1]]
        if len(cells) == 3 and cells[0].startswith("`"):
            indexes.append((cells[0].strip("`"), tuple(cells[1].strip("`()").split(", "))))
    return tables, foreign_keys, unique, indexes


def test_schema_matches_every_documented_column_key_index_and_default(db):
    tables, foreign_keys, unique, indexes = definition()
    actual_tables = {row["name"] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    assert actual_tables == set(tables)
    assert len(tables) == 12 and sum(map(len, tables.values())) == 99
    actual_foreign_keys, actual_unique, actual_indexes = [], [], []
    for table, columns in tables.items():
        actual = list(db.execute(f'PRAGMA table_info("{table}")'))
        assert [(row["name"], row["type"], bool(row["notnull"])) for row in actual] == [
            (name, "TEXT" if kind == "TEXT(JSON)" else kind, "필수" in flags) for name, kind, flags in columns]
        assert [row["name"] for row in sorted(actual, key=lambda row: row["pk"]) if row["pk"]] == [
            name for name, _, flags in columns if "PK" in flags]
        for row, (_, _, flags) in zip(actual, columns):
            expected = re.search(r"기본 `([^`]+)`", flags)
            assert row["dflt_value"] == (None if not expected else "0" if expected[1] == "0" else "'" + expected[1] + "'")
        groups = defaultdict(list)
        for row in db.execute(f'PRAGMA foreign_key_list("{table}")'):
            assert row["on_delete"] == row["on_update"] == "RESTRICT"
            groups[row["id"]].append(row)
        for rows in groups.values():
            rows.sort(key=lambda row: row["seq"])
            actual_foreign_keys.append((table, tuple(row["from"] for row in rows), rows[0]["table"], tuple(row["to"] for row in rows)))
        for row in db.execute(f'PRAGMA index_list("{table}")'):
            fields = tuple(field["name"] for field in db.execute(f'PRAGMA index_info("{row["name"]}")'))
            if row["origin"] == "u":
                actual_unique.append((table, fields))
            elif row["origin"] == "c":
                actual_indexes.append((table, fields))
    assert sorted(actual_foreign_keys) == sorted(foreign_keys) and len(foreign_keys) == 19
    assert sorted(actual_unique) == sorted(unique) and len(unique) == 2
    assert sorted(actual_indexes) == sorted(indexes) and len(indexes) == 11
    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert all(row["strict"] == 1 and row["wr"] == 0 for row in db.execute("PRAGMA table_list") if row["name"] in tables)
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert len(db.execute("SELECT name FROM sqlite_schema WHERE type='trigger'").fetchall()) == 12


@pytest.mark.parametrize("table,column,value", [
    ("analysis_job", "progress", -1), ("analysis_job", "progress", 100.1),
    ("analysis_job", "status", "unknown"), ("analysis_job", "target_date", "2026/10/06"),
    ("analysis_job", "created_at", "2026-10-26T00:00:00"),
    ("analysis_job", "created_at", "2026-10-26T00:00:00.Z"),
    ("log_file", "size_bytes", -1), ("log_file", "read_offset", 1001),
    ("log_file", "read_offset", -1), ("log_file", "line_count", -1),
    ("log_file", "source_file", "date\\test.log"),
    ("execution", "ordinal", 0), ("execution", "execution_type", "unknown"),
    ("execution", "step_no", 2), ("execution", "pairing_status", "unknown"),
    ("parsed_event", "byte_offset", -1), ("parsed_event", "event_type", "unknown"),
    ("parsed_event", "process_type", "PROC"), ("parsed_event", "parse_status", "unknown"),
    ("parsed_event", "level", "INFO"), ("parsed_event", "level_source", "rule"),
    ("parsed_event", "unparsed_reason", "no_rule_matched"),
    ("parsed_event", "ts", "2026-10-06T23:59:59."),
    ("parsed_event", "ts", "2026-10-06T23:59:59.1234567"),
    ("parsed_event", "ts", "2026-10-06T23:59:59.abc"),
    ("parsed_event", "event_id", "Module1/test.log:0"),
    ("parsed_event", "event_id", "Module1/test.log:01"),
    ("parsed_event", "event_id", "Module1/test.log:not-a-line"),
])
def test_row_constraints_reject_invalid_values(db, table, column, value):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(f'UPDATE "{table}" SET "{column}"=?', (value,))


@pytest.mark.parametrize("table,column,value", [
    ("analysis_job", "config_json", "not-json"), ("analysis_job", "config_json", "[]"),
    ("analysis_job", "error_json", "null"), ("log_file", "parse_stats_json", "5"),
    ("parsed_event", "args_json", "{}"), ("parsed_event", "params_json", "null"),
    ("parsed_event", "attrs_json", "[]"), ("execution", "metrics_json", "false"),
    ("incident", "feedback_json", "{}"), ("incident", "metrics_json", "[1]"),
])
def test_json_validity_and_container_types(db, table, column, value):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(f'UPDATE "{table}" SET "{column}"=?', (value,))


@pytest.mark.parametrize("column,value", [("line_count", 0.5), ("read_offset", "offset"), ("size_bytes", b"bytes")])
def test_strict_numeric_types(db, column, value):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(f'UPDATE log_file SET "{column}"=?', (value,))


@pytest.mark.parametrize("table,values", [
    ("log_file", dict(job_id="missing", file_id="f", source_root="Module1", source_file="other.log", size_bytes=0, mtime=0)),
    ("parsed_event", event("Module1/other.log:1", file_id="missing")),
    ("parsed_event", event("Module1/other.log:1", job_id="j2", execution_id="x1")),
    ("execution", execution("missing-job", job_id="missing")),
    ("execution", execution("child", job_id="j2", parent_execution_id="x1")),
    ("execution", execution("start", job_id="j2", start_event_id="Module1/test.log:1")),
    ("execution", execution("end", job_id="j2", end_event_id="Module1/test.log:2")),
    ("execution", execution("base", baseline_id="missing")),
    ("event_link", dict(job_id="j2", from_event_id="Module1/test.log:1", to_event_id="Module1/test.log:2", link_type="call", certainty="confirmed", reason="test")),
    ("baseline_execution", dict(baseline_id="missing", job_id="j1", execution_id="x1", included=1)),
    ("baseline_execution", dict(baseline_id="b1", job_id="j2", execution_id="x1", included=1)),
    ("incident", dict(job_id="missing", incident_id="new", candidate_type="error", metrics_json="{}")),
    ("incident", dict(job_id="j2", incident_id="new", execution_id="x1", candidate_type="error", metrics_json="{}")),
    ("incident_evidence", dict(job_id="j2", incident_id="i1", event_id="Module1/test.log:1", role="trigger")),
    ("ai_analysis", dict(job_id="j2", analysis_id="a", incident_id="i1", purpose="explanation", status="queued", input_json="{}", requested_at=NOW)),
])
def test_foreign_keys_block_missing_and_other_job_references(db, table, values):
    with pytest.raises(sqlite3.IntegrityError):
        insert(db, table, values)


@pytest.mark.parametrize("status", ["draft", "validated"])
@pytest.mark.parametrize("table", ["analysis_job", "normal_baseline"])
def test_only_approved_profile_can_be_used(db, status, table):
    profile = dict(PROFILE, name="candidate", status=status)
    version = f"candidate-v{profile['version']}"
    insert(db, "parsing_profile", dict(profile_version=version, profile_json=json.dumps(profile)))
    values = job("new") if table == "analysis_job" else dict(baseline_id="new", module_id="Module1", recipe="R1",
        process_type="PROC", version=2, metrics_json="{}")
    values["profile_version"] = version
    with pytest.raises(sqlite3.IntegrityError, match="approved parsing_profile"):
        insert(db, table, values)
    if table == "analysis_job":
        with pytest.raises(sqlite3.IntegrityError, match="approved parsing_profile"):
            db.execute("UPDATE analysis_job SET profile_version=? WHERE job_id='j1'", (version,))


@pytest.mark.parametrize("changes", [dict(name="other"), dict(version=0), dict(version=1.5), dict(status="invalid"),
                                    dict(source="unknown"), dict(log_types=[]), dict(source=None)])
def test_profile_identity_and_required_keys(db, changes):
    profile = dict(PROFILE, name="candidate")
    profile.update(changes)
    with pytest.raises(sqlite3.IntegrityError):
        insert(db, "parsing_profile", dict(profile_version=f"candidate-v{PROFILE['version']}", profile_json=json.dumps(profile)))


def test_missing_profile_json_keys_cannot_pass_check_as_null(db):
    profile = dict(PROFILE, name="candidate")
    del profile["status"]
    with pytest.raises(sqlite3.IntegrityError):
        insert(db, "parsing_profile", dict(profile_version=f"candidate-v{PROFILE['version']}", profile_json=json.dumps(profile)))


def test_approved_profile_and_baseline_are_not_overwritten(db):
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        db.execute("UPDATE parsing_profile SET profile_json=?", (json.dumps(dict(PROFILE, description="changed")),))
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        db.execute("UPDATE normal_baseline SET metrics_json=?", ('{"changed":true}',))
    db.execute("UPDATE parsing_profile SET validation_json=?", ('{"checked":true}',))


def test_replace_cannot_overwrite_unused_approved_profile(db):
    profile = dict(PROFILE, name="unused")
    version = f"unused-v{profile['version']}"
    insert(db, "parsing_profile", dict(profile_version=version, profile_json=json.dumps(profile)))
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        db.execute("INSERT OR REPLACE INTO parsing_profile(profile_version,profile_json) VALUES(?,?)",
                   (version, json.dumps(dict(profile, description="changed"))))
    assert json.loads(db.execute("SELECT profile_json FROM parsing_profile WHERE profile_version=?", (version,)).fetchone()[0]) == profile


@pytest.mark.parametrize("baseline_id", ["b1", "replacement"])
def test_replace_cannot_overwrite_baseline_pk_or_scope_version(db, baseline_id):
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        db.execute("""INSERT OR REPLACE INTO normal_baseline
            (baseline_id,profile_version,module_id,recipe,process_type,version,metrics_json)
            VALUES(?,?,'Module1','R1','PROC',1,'{}')""", (baseline_id, PROFILE_ID))
    assert db.execute("SELECT baseline_id FROM normal_baseline").fetchone()[0] == "b1"


def test_draft_profile_can_be_edited_then_approved(db):
    profile = dict(PROFILE, name="candidate", status="draft")
    version = f"candidate-v{profile['version']}"
    insert(db, "parsing_profile", dict(profile_version=version, profile_json=json.dumps(profile)))
    profile["status"] = "approved"
    db.execute("UPDATE parsing_profile SET profile_json=? WHERE profile_version=?", (json.dumps(profile), version))
    values = job("new")
    values["profile_version"] = version
    insert(db, "analysis_job", values)


def test_parent_cycle_and_self_reference_are_blocked(db):
    insert(db, "execution", execution("child", parent_execution_id="x1", execution_type="step"))
    insert(db, "execution", execution("grandchild", parent_execution_id="child", execution_type="function"))
    with pytest.raises(sqlite3.IntegrityError, match="cycle"):
        db.execute("UPDATE execution SET parent_execution_id='grandchild' WHERE execution_id='x1'")
    with pytest.raises(sqlite3.IntegrityError):
        insert(db, "execution", execution("self", parent_execution_id="self"))


def test_pk_unique_constraints(db):
    with pytest.raises(sqlite3.IntegrityError):
        insert(db, "parsed_event", event())
    with pytest.raises(sqlite3.IntegrityError):
        insert(db, "log_file", dict(job_id="j1", file_id="different", source_root="Module1", source_file="test.log", size_bytes=0, mtime=0))
    with pytest.raises(sqlite3.IntegrityError):
        insert(db, "normal_baseline", dict(baseline_id="different", profile_version=PROFILE_ID, module_id="Module1",
            recipe="R1", process_type="PROC", version=1, metrics_json="{}"))


@pytest.mark.parametrize("from_id,to_id,kind,certainty", [
    ("Module1/test.log:1", "Module1/test.log:1", "call", "confirmed"),
    ("Module1/test.log:2", "Module1/test.log:1", "duplicate", "confirmed"),
    ("Module1/test.log:1", "Module1/test.log:2", "invalid", "confirmed"),
    ("Module1/test.log:1", "Module1/test.log:2", "call", "invalid"),
])
def test_event_link_constraints(db, from_id, to_id, kind, certainty):
    with pytest.raises(sqlite3.IntegrityError):
        insert(db, "event_link", dict(job_id="j1", from_event_id=from_id, to_event_id=to_id,
                                     link_type=kind, certainty=certainty, reason="test"))


@pytest.mark.parametrize("status", ["completed", "failed", "cancelled"])
def test_job_terminal_state_requires_finished_time(db, status):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE analysis_job SET status=?,started_at=? WHERE job_id='j1'", (status, NOW))
    db.execute("UPDATE analysis_job SET status=?,started_at=?,finished_at=? WHERE job_id='j1'", (status, NOW, NOW))


@pytest.mark.parametrize("change", [dict(included=-1), dict(included=2)])
def test_baseline_included_is_boolean(db, change):
    with pytest.raises(sqlite3.IntegrityError):
        insert(db, "baseline_execution", dict(baseline_id="b1", job_id="j1", execution_id="x1", **change))


@pytest.mark.parametrize("change", [dict(version=0), dict(process_type="UNKNOWN"), dict(metrics_json="[]")])
def test_baseline_row_constraints(db, change):
    values = dict(baseline_id="new", profile_version=PROFILE_ID, module_id="Module1", recipe="R1",
                  process_type="PROC", version=2, metrics_json="{}")
    values.update(change)
    with pytest.raises(sqlite3.IntegrityError):
        insert(db, "normal_baseline", values)


def test_multiple_evidence_roles_are_valid_but_unknown_role_is_not(db):
    for role in ("trigger", "boundary"):
        insert(db, "incident_evidence", dict(job_id="j1", incident_id="i1", event_id="Module1/test.log:1", role=role))
    with pytest.raises(sqlite3.IntegrityError):
        insert(db, "incident_evidence", dict(job_id="j1", incident_id="i1", event_id="Module1/test.log:1", role="unknown"))


def test_referenced_execution_key_cannot_be_updated(db):
    insert(db, "execution", execution("child", parent_execution_id="x1"))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE execution SET execution_id='renamed' WHERE execution_id='x1'")


@pytest.mark.parametrize("change", [dict(purpose="invalid"), dict(status="invalid"), dict(status="completed"),
                                    dict(status="failed"), dict(status="completed", finished_at=NOW),
                                    dict(response_json="[]"), dict(validation_json="[]")])
def test_ai_request_constraints(db, change):
    values = dict(job_id="j1", analysis_id="a", incident_id="i1", purpose="explanation", status="queued",
                  input_json="{}", requested_at=NOW)
    values.update(change)
    with pytest.raises(sqlite3.IntegrityError):
        insert(db, "ai_analysis", values)


def test_valid_execution_ai_and_protected_training_workflow(db):
    db.execute("UPDATE execution SET start_event_id=?,end_event_id=?,pairing_status='paired',baseline_id='b1' WHERE execution_id='x1'",
               ("Module1/test.log:1", "Module1/test.log:2"))
    db.execute("UPDATE parsed_event SET execution_id='x1' WHERE job_id='j1'")
    insert(db, "incident_evidence", dict(job_id="j1", incident_id="i1", event_id="Module1/test.log:1", role="trigger"))
    insert(db, "ai_analysis", dict(job_id="j1", analysis_id="a", incident_id="i1", purpose="explanation",
        status="completed", input_json="{}", response_json="{}", requested_at=NOW, finished_at=NOW))
    db.execute("UPDATE analysis_job SET status='completed',started_at=?,finished_at=?,progress=100 WHERE job_id='j1'", (NOW, NOW))
    insert(db, "baseline_execution", dict(baseline_id="b1", job_id="j1", execution_id="x1", included=1))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("DELETE FROM execution WHERE job_id='j1'")
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_safe_job_delete_after_circular_references_are_cleared(db):
    db.execute("UPDATE execution SET start_event_id=? WHERE job_id='j1'", ("Module1/test.log:1",))
    db.execute("UPDATE parsed_event SET execution_id='x1' WHERE job_id='j1'")
    for table in ("ai_analysis", "incident_evidence", "event_link", "incident"):
        db.execute(f"DELETE FROM {table} WHERE job_id='j1'")
    db.execute("UPDATE parsed_event SET execution_id=NULL WHERE job_id='j1'")
    db.execute("UPDATE execution SET parent_execution_id=NULL,start_event_id=NULL,end_event_id=NULL WHERE job_id='j1'")
    for table in ("execution", "parsed_event", "log_file", "analysis_job"):
        db.execute(f"DELETE FROM {table} WHERE job_id='j1'")
    db.commit()
    assert db.execute("SELECT 1 FROM analysis_job WHERE job_id='j1'").fetchone() is None
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_data_samples_roundtrip_using_the_actual_schema(db):
    profile = ParsingProfile.model_validate(PROFILE)
    stored = db.execute("SELECT profile_json FROM parsing_profile WHERE profile_version=?", (PROFILE_ID,)).fetchone()[0]
    assert ParsingProfile.model_validate_json(stored) == profile
    files = {}
    columns = [row["name"] for row in db.execute("PRAGMA table_info(parsed_event)")]
    samples = (ROOT / "backend/parsing/examples/parsed_events.sample.jsonl").read_text(encoding="utf-8").splitlines()
    for line in samples:
        source = ParsedEvent.model_validate_json(line)
        key = (source.source_root, source.source_file)
        if key not in files:
            files[key] = f"sample-{len(files)}"
            insert(db, "log_file", dict(job_id="j1", file_id=files[key], source_root=key[0], source_file=key[1],
                log_type=source.log_type, size_bytes=10000000, mtime=0))
        data = source.model_dump(mode="json")
        values = {name: data.get(name) for name in columns}
        values.update(job_id="j1", file_id=files[key])
        for name in ("args", "params", "attrs"):
            values[name + "_json"] = json.dumps(data[name], ensure_ascii=False)
        insert(db, "parsed_event", values)
        result = dict(db.execute("""SELECT e.*, f.source_root,f.source_file,f.log_type,j.profile_version
            FROM parsed_event e JOIN log_file f USING(job_id,file_id) JOIN analysis_job j USING(job_id)
            WHERE e.job_id='j1' AND e.event_id=?""", (source.event_id,)).fetchone())
        for name in ("job_id", "file_id", "execution_id"):
            result.pop(name)
        result["line_no"] = int(result["event_id"].rsplit(":", 1)[1])
        for name in ("args", "params", "attrs"):
            result[name] = json.loads(result.pop(name + "_json"))
        assert ParsedEvent.model_validate(result) == source


@pytest.mark.parametrize("timestamp", ["2026-10-06T18:22:41", "2026-10-06T18:22:41.5", "2026-10-06T18:22:41.500000", "2026-10-06T18:22:41.000001"])
def test_original_timestamp_precision_is_preserved(db, timestamp):
    db.execute("UPDATE parsed_event SET ts=?", (timestamp,))
    assert db.execute("SELECT ts FROM parsed_event LIMIT 1").fetchone()[0] == timestamp


def test_failed_bootstrap_rolls_back_without_touching_existing_tables():
    connection = sqlite3.connect(":memory:")
    try:
        connection.execute("CREATE TABLE normal_baseline (existing TEXT)")
        with pytest.raises(sqlite3.OperationalError, match="already exists"):
            connection.executescript(SCHEMA.read_text(encoding="utf-8"))
        connection.rollback()
        assert [row[0] for row in connection.execute("SELECT name FROM sqlite_schema WHERE type='table'")] == ["normal_baseline"]
    finally:
        connection.close()


def test_mermaid_svg_and_erdcloud_match_the_authoritative_definition():
    tables, foreign_keys, _, _ = definition()
    architecture = ROOT / "docs/architecture"
    mermaid = (architecture / "ERD.mmd").read_text(encoding="utf-8")
    blocks = dict(re.findall(r"^    ([a-z_]+) \{\n([\s\S]*?)^    \}", mermaid, re.M))
    assert set(blocks) == set(tables)
    for table, columns in tables.items():
        actual = re.findall(r"^        (TEXT(?:\(JSON\))?|INTEGER|REAL) ([a-z_]+)(?: ([A-Z,]+))?$", blocks[table], re.M)
        expected = [(kind, name, ",".join(flag for flag in ("PK", "FK") if flag in flags))
                    for name, kind, flags in columns]
        assert actual == expected, table

    svg = ET.parse(architecture / "images/SHERLOG_ERD.svg").getroot()
    ns = {"svg": "http://www.w3.org/2000/svg"}
    nodes = {group.find("svg:title", ns).text: group for group in svg.findall(".//svg:g", ns)
             if group.get("class") == "node"}
    assert set(nodes) == set(tables)
    for table, columns in tables.items():
        labels = [element.text or "" for element in nodes[table].findall("svg:text", ns)]
        assert len(labels) == 2 + 3 * len(columns)
        for index, (name, kind, flags) in enumerate(columns):
            key, label, data_type = labels[2 + index * 3:5 + index * 3]
            assert label == name and data_type == kind
            assert set(key.replace("/", " ").split()) == {flag for flag in ("PK", "FK") if flag in flags}
    assert len([group for group in svg.findall(".//svg:g", ns) if group.get("class") == "edge"]) == 19

    sql = (architecture / "ERD_CLOUD.sql").read_text(encoding="utf-8")
    cloud_tables = dict(re.findall(r"CREATE TABLE `([a-z_]+)` \((.*?)\) ENGINE=", sql, re.S))
    assert set(cloud_tables) == set(tables)
    for table, columns in tables.items():
        assert re.findall(r"^  `([a-z_]+)` ", cloud_tables[table], re.M) == [column[0] for column in columns]
    raw_keys = re.findall(r"ALTER TABLE `([a-z_]+)`\s+ADD CONSTRAINT `[^`]+` FOREIGN KEY \(([^)]+)\)\s+REFERENCES `([a-z_]+)` \(([^)]+)\)", sql)
    keys = [(child, tuple(part.strip(" `") for part in fields.split(",")), parent,
             tuple(part.strip(" `") for part in parent_fields.split(",")))
            for child, fields, parent, parent_fields in raw_keys]
    assert sorted(keys) == sorted(foreign_keys)
