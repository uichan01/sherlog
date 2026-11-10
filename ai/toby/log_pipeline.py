"""Merge timestamped files, parse events, and reconstruct observable executions.

Only relationships supported by a Run/End pair or an unambiguous time interval
are recorded. A time assignment is never described as a proven call edge.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path
import re
import sqlite3

HEADER = re.compile(r"^\[(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d\.\d{3})\]\[([^]]+)\]\s*(.*)$")
SOURCE = re.compile(r"^\s*\([^)]*\)\s*")
MODULE = re.compile(r"\[([^]]+)\]\s*===>")
MODULE_AFTER_ARROW = re.compile(r"===>\s*\[([^]]+)\]")
MODULE_PREFIX = re.compile(r"^\[([^]]+)\]")
RUN = re.compile(r"===>\s*Run\s+(.+?)(?:\s+mode\b|\s+Process\.?|\.?$)", re.I)
END = re.compile(r"===>\s*End\s*(.*?)\s*mode\s*\[([^]]+)\]", re.I)
STEP = re.compile(r"\bRun\s+(\d+)\s+Step\s*\[([^]]+)\]", re.I)
RECIPE = re.compile(r"([^\s/\\]+\.rcp)\b", re.I)
NUMBER = re.compile(r"(?<![\w])[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
MEASURE = re.compile(r"\b([A-Za-z][\w ]{0,35}?)\s*(?:=|:)\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*(?:\[([^]]+)\]|([A-Za-z%/]+))?", re.I)


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS events (
      id INTEGER PRIMARY KEY, ts TEXT NOT NULL, pm TEXT NOT NULL, module TEXT NOT NULL,
      message TEXT NOT NULL, template TEXT NOT NULL, kind TEXT NOT NULL,
      source_file TEXT NOT NULL, source_line INTEGER NOT NULL,
      process_id INTEGER, step_id INTEGER, execution_id INTEGER,
      association TEXT NOT NULL DEFAULT 'unassigned');
    CREATE UNIQUE INDEX IF NOT EXISTS source_identity ON events(source_file,source_line);
    CREATE INDEX IF NOT EXISTS event_time ON events(pm,ts,id);
    CREATE INDEX IF NOT EXISTS event_process ON events(process_id,ts,id);
    CREATE INDEX IF NOT EXISTS event_execution ON events(execution_id,ts,id);
    CREATE TABLE IF NOT EXISTS executions (
      id INTEGER PRIMARY KEY, kind TEXT NOT NULL, pm TEXT NOT NULL, module TEXT NOT NULL,
      name TEXT NOT NULL, recipe TEXT, parent_id INTEGER, start_event_id INTEGER NOT NULL,
      end_event_id INTEGER, start_ts TEXT NOT NULL, end_ts TEXT, status TEXT NOT NULL,
      edge_basis TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS execution_time ON executions(pm,start_ts,end_ts);
    CREATE TABLE IF NOT EXISTS readings (
      event_id INTEGER NOT NULL, metric TEXT NOT NULL, value REAL NOT NULL, unit TEXT NOT NULL,
      PRIMARY KEY(event_id,metric,unit));
    CREATE INDEX IF NOT EXISTS reading_metric ON readings(metric,unit,value);
    CREATE TABLE IF NOT EXISTS alarm_observations (
      event_id INTEGER PRIMARY KEY, action TEXT NOT NULL, alarm_id TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS alarm_identity ON alarm_observations(alarm_id,event_id);
    """)
    return db


def classify(message: str) -> str:
    if STEP.search(message):
        return "step_start"
    if "===>" in message and RUN.search(message):
        return "run"
    if "===>" in message and END.search(message):
        return "end"
    if "ALARM" in message.upper():
        return "alarm"
    if re.search(r"\b(ERROR|TIMEOUT|INTERLOCK|EXCEPTION|FAULT)\b", message, re.I):
        return "error"
    if re.search(r"\b(WARN(?:ING)?|RETRY)\b", message, re.I):
        return "warning"
    return "detail"


def extract_readings(message: str):
    for match in MEASURE.finditer(message):
        metric = " ".join(match.group(1).lower().split())
        if metric in {"step", "alarm", "error", "line", "code"}:
            continue
        yield metric, float(match.group(2)), (match.group(3) or match.group(4) or "").strip()


def insert_event(db, *, ts, pm, message, source_file, source_line):
    """Shared event semantics for file ingestion and backend stored messages."""
    message = SOURCE.sub("", message)
    submodule = MODULE.search(message) or MODULE_AFTER_ARROW.search(message) or MODULE_PREFIX.search(message)
    module = submodule.group(1) if submodule else re.sub(r"_\d+$", "", Path(source_file).stem)
    cur = db.execute("""INSERT OR IGNORE INTO events
        (ts,pm,module,message,template,kind,source_file,source_line) VALUES(?,?,?,?,?,?,?,?)""",
        (ts, pm, module, message, NUMBER.sub("<NUM>", message), classify(message), source_file, source_line))
    if not cur.rowcount:
        return None
    for metric, value, unit in extract_readings(message):
        db.execute("INSERT OR IGNORE INTO readings VALUES(?,?,?,?)", (cur.lastrowid, metric, value, unit))
    from .alarm_lifecycle import record_alarm
    record_alarm(db, cur.lastrowid, message)
    return cur.lastrowid


def ingest(db: sqlite3.Connection, log_dir: Path) -> dict:
    if not log_dir.is_dir():
        raise FileNotFoundError(log_dir)
    files = sorted(log_dir.rglob("*.log"))
    invalid = 0
    inserted = 0
    for file in files:
        with file.open("r", encoding="utf-8-sig", errors="replace") as stream:
            for line_no, raw in enumerate(stream, 1):
                line = raw.rstrip("\r\n")
                match = HEADER.match(line)
                if not match:
                    invalid += 1
                    continue
                ts, pm, rest = match.groups()
                try:
                    time = datetime.strptime(ts, "%Y/%m/%d %H:%M:%S.%f").isoformat(timespec="milliseconds")
                except ValueError:
                    invalid += 1
                    continue
                if insert_event(db, ts=time, pm=pm, message=rest,
                                source_file=str(file.relative_to(log_dir)), source_line=line_no) is not None:
                    inserted += 1
    db.commit()
    reconstruct(db)
    return {"files": len(files), "events_inserted": inserted, "unparsed_lines": invalid,
            "processes": db.execute("SELECT count(*) FROM executions WHERE kind='process'").fetchone()[0],
            "incidents_possible": db.execute("SELECT count(*) FROM events WHERE kind IN ('error','alarm','end')").fetchone()[0]}


def reconstruct(db: sqlite3.Connection) -> None:
    """Rebuild assignments from parsed content; no scenario labels or fixed Step IDs."""
    db.execute("DELETE FROM executions")
    db.execute("UPDATE events SET process_id=NULL,step_id=NULL,execution_id=NULL,association='unassigned'")
    rows = db.execute("SELECT * FROM events ORDER BY pm,ts,id").fetchall()
    by_pm: dict[str,list] = defaultdict(list)
    for row in rows:
        by_pm[row["pm"]].append(row)
    for pm, group in by_pm.items():
        # The sequence and module files often repeat the same structural line.
        # Keep both raw rows, but count that observed Run/End/Step only once.
        seen_structure=set()
        logical=[]
        for row in group:
            if row["kind"] in ("run","end","step_start"):
                key=(row["ts"],row["module"],row["kind"],row["message"])
                if key in seen_structure:
                    continue
                seen_structure.add(key)
            logical.append(row)
        roots = []
        opened = None
        for row in logical:
            msg = row["message"]
            if row["kind"] == "run" and re.search(r"\bRun\s+PROCESS\b", msg, re.I):
                if opened is not None:
                    db.execute("UPDATE executions SET end_ts=?,status='END_NOT_RECORDED' WHERE id=?",
                               (row["ts"], opened))
                recipe_match = RECIPE.search(msg)
                recipe = recipe_match.group(1) if recipe_match else None
                opened = db.execute("""INSERT INTO executions
                  (kind,pm,module,name,recipe,parent_id,start_event_id,start_ts,status,edge_basis)
                  VALUES('process',?,?,?,?,NULL,?,?,'OPEN','direct_run')""",
                  (pm, row["module"], "PROCESS", recipe, row["id"], row["ts"])).lastrowid
                roots.append(opened)
                db.execute("UPDATE events SET process_id=?,execution_id=?,association='direct_run' WHERE id=?",
                           (opened, opened, row["id"]))
            elif (opened is not None and row["kind"] == "end"
                  and row["module"] == db.execute("SELECT module FROM executions WHERE id=?", (opened,)).fetchone()[0]
                  and re.search(r"\bEnd\s*mode\b", msg, re.I)):
                status = END.search(msg).group(2).upper()
                db.execute("UPDATE executions SET end_event_id=?,end_ts=?,status=? WHERE id=?",
                           (row["id"], row["ts"], status, opened))
                db.execute("UPDATE events SET process_id=?,execution_id=?,association='direct_end' WHERE id=?",
                           (opened, opened, row["id"]))
                opened = None
        for root_id in roots:
            root = db.execute("SELECT * FROM executions WHERE id=?", (root_id,)).fetchone()
            end = root["end_ts"] or group[-1]["ts"]
            # Intervals from another overlapping process remain unassigned.
            overlap = db.execute("""SELECT count(*) FROM executions WHERE kind='process' AND pm=? AND id<>?
                AND start_ts<=? AND coalesce(end_ts,?)>=?""",
                (pm, root_id, end, group[-1]["ts"], root["start_ts"])).fetchone()[0]
            if overlap:
                continue
            db.execute("""UPDATE events SET process_id=?,association='time_only' WHERE pm=?
                AND ts>=? AND ts<=? AND process_id IS NULL""", (root_id, pm, root["start_ts"], end))
            members = db.execute("SELECT * FROM events WHERE process_id=? ORDER BY ts,id", (root_id,)).fetchall()
            member_seen=set()
            unique_members=[]
            for event in members:
                if event["kind"] in ("run","end","step_start"):
                    key=(event["ts"],event["module"],event["kind"],event["message"])
                    if key in member_seen:
                        continue
                    member_seen.add(key)
                unique_members.append(event)
            members=unique_members
            steps = []
            for event in members:
                found = STEP.search(event["message"])
                if not found:
                    continue
                step_id = db.execute("""INSERT INTO executions
                    (kind,pm,module,name,recipe,parent_id,start_event_id,start_ts,status,edge_basis)
                    VALUES('step',?,?,?,?,?,?,?,'BOUNDARY_INFERRED','observed_step_start')""",
                    (pm,event["module"],f"Step {found.group(1)} [{found.group(2)}]",root["recipe"],
                     root_id,event["id"],event["ts"])).lastrowid
                steps.append((step_id,event["ts"],event["id"]))
            for index,(step_id,start,start_event_id) in enumerate(steps):
                finish = steps[index+1][1] if index+1<len(steps) else end
                db.execute("UPDATE executions SET end_ts=? WHERE id=?", (finish,step_id))
                db.execute("""UPDATE events SET step_id=? WHERE process_id=? AND ts>=? AND ts<?""",
                           (step_id,root_id,start,finish))
                db.execute("UPDATE events SET execution_id=?,association='observed_step_start' WHERE id=?",
                           (step_id,start_event_id))
            members=[db.execute("SELECT * FROM events WHERE id=?",(e["id"],)).fetchone() for e in members]
            stacks: dict[tuple[str,str],list[int]] = defaultdict(list)
            for event in members:
                msg = event["message"]
                if event["id"] == root["start_event_id"] or event["id"] == root["end_event_id"] or STEP.search(msg):
                    continue
                if event["kind"] == "run":
                    found = RUN.search(msg)
                    if not found:
                        continue
                    name = found.group(1).strip().split()[0]
                    if name.upper() == "PROCESS":
                        continue
                    key = (event["module"],name)
                    parent = event["step_id"] or root_id
                    if stacks[key]:
                        previous=stacks[key].pop()
                        db.execute("UPDATE executions SET end_ts=?,status='END_NOT_RECORDED' WHERE id=?",
                                   (event["ts"],previous))
                    eid = db.execute("""INSERT INTO executions
                       (kind,pm,module,name,recipe,parent_id,start_event_id,start_ts,status,edge_basis)
                       VALUES('function',?,?,?,?,?,?,?,'OPEN','observed_run_with_time_parent')""",
                       (pm,event["module"],name,root["recipe"],parent,event["id"],event["ts"])).lastrowid
                    stacks[key].append(eid)
                    db.execute("UPDATE events SET execution_id=?,association='direct_run' WHERE id=?",(eid,event["id"]))
                elif event["kind"] == "end":
                    found = END.search(msg)
                    if not found:
                        continue
                    name = found.group(1).strip().split()[0] if found.group(1).strip() else ""
                    key = (event["module"],name)
                    if key not in stacks or not stacks[key]:
                        continue
                    eid = stacks[key].pop()
                    db.execute("UPDATE executions SET end_event_id=?,end_ts=?,status=? WHERE id=?",
                               (event["id"],event["ts"],found.group(2).upper(),eid))
                    db.execute("UPDATE events SET execution_id=?,association='direct_end' WHERE id=?",(eid,event["id"]))
            # An event belongs to the innermost same-module observed function only when unique.
            functions = db.execute("SELECT * FROM executions WHERE kind='function' AND parent_id IN (SELECT id FROM executions WHERE id=? OR parent_id=?)",(root_id,root_id)).fetchall()
            functions_by_module = defaultdict(list)
            for function in functions:
                functions_by_module[function['module']].append(function)
            members=[db.execute("SELECT * FROM events WHERE id=?",(e["id"],)).fetchone() for e in members]
            for event in members:
                if event["execution_id"] is not None or event["id"] == root["start_event_id"]:
                    continue
                matches = [f for f in functions_by_module[event['module']] if f["start_ts"]<=event["ts"]
                           and (f["end_ts"] is None or event["ts"]<=f["end_ts"])]
                if len(matches)==1:
                    db.execute("UPDATE events SET execution_id=?,association='time_within_function' WHERE id=?",
                               (matches[0]["id"],event["id"]))
                elif event["step_id"] is not None:
                    db.execute("UPDATE events SET execution_id=? WHERE id=?",(event["step_id"],event["id"]))
                else:
                    db.execute("UPDATE events SET execution_id=? WHERE id=?",(root_id,event["id"]))
        # Independent function sessions outside any observed PROCESS are also
        # valid rule incidents. Their presence must not be silently discarded.
        outside_stack: dict[tuple[str,str],list[int]]=defaultdict(list)
        for event in logical:
            current=db.execute("SELECT process_id FROM events WHERE id=?",(event["id"],)).fetchone()[0]
            if current is not None:
                continue
            msg=event["message"]
            if event["kind"]=="run":
                found=RUN.search(msg)
                if not found or found.group(1).strip().upper().startswith("PROCESS"):
                    continue
                name=found.group(1).strip().split()[0]
                key=(event["module"],name)
                if outside_stack[key]:
                    old=outside_stack[key].pop()
                    db.execute("UPDATE executions SET end_ts=?,status='END_NOT_RECORDED' WHERE id=?",
                               (event["ts"],old))
                eid=db.execute("""INSERT INTO executions
                   (kind,pm,module,name,recipe,parent_id,start_event_id,start_ts,status,edge_basis)
                   VALUES('function',?,?,?,NULL,NULL,?,?,'OPEN','direct_run')""",
                   (pm,event["module"],name,event["id"],event["ts"])).lastrowid
                outside_stack[key].append(eid)
                db.execute("UPDATE events SET execution_id=?,association='direct_run' WHERE id=?",(eid,event["id"]))
            elif event["kind"]=="end":
                found=END.search(msg)
                if not found or not found.group(1).strip():
                    continue
                name=found.group(1).strip().split()[0]
                key=(event["module"],name)
                if outside_stack[key]:
                    eid=outside_stack[key].pop()
                    db.execute("UPDATE executions SET end_event_id=?,end_ts=?,status=? WHERE id=?",
                               (event["id"],event["ts"],found.group(2).upper(),eid))
                    db.execute("UPDATE events SET execution_id=?,association='direct_end' WHERE id=?",(eid,event["id"]))
        outside_functions=db.execute("""SELECT * FROM executions WHERE kind='function' AND pm=?
            AND parent_id IS NULL AND end_ts IS NOT NULL""",(pm,)).fetchall()
        outside_by_module = defaultdict(list)
        for function in outside_functions:
            outside_by_module[function['module']].append(function)
        for event in group:
            current=db.execute("SELECT process_id,execution_id FROM events WHERE id=?",(event["id"],)).fetchone()
            if current[0] is not None or current[1] is not None:
                continue
            matches=[f for f in outside_by_module[event['module']]
                     if f["start_ts"]<=event["ts"]<=f["end_ts"]]
            if len(matches)==1:
                db.execute("UPDATE events SET execution_id=?,association='time_within_function' WHERE id=?",
                           (matches[0]["id"],event["id"]))
    db.commit()
