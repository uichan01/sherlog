"""Observed incident candidates; every rule cites a real input event."""
from __future__ import annotations

import re
import sqlite3


def detect(db: sqlite3.Connection) -> list[dict]:
    incidents = []
    seen = set()

    def add(kind: str, event_id: int, process_id: int | None, execution_id: int | None, detail: str):
        event=db.execute("SELECT pm,ts,module,message FROM events WHERE id=?",(event_id,)).fetchone()
        key = (kind,*tuple(event))
        if key in seen:
            return
        seen.add(key)
        incidents.append({"incident_id":f"I-{len(incidents)+1:06d}","kind":kind,
                          "anchor_event_id":event_id,"process_id":process_id,
                          "execution_id":execution_id,"detail":detail})

    for e in db.execute("SELECT * FROM events WHERE kind IN ('error','alarm') ORDER BY ts,id"):
        if e["kind"] == "alarm" and "CLEARED" in e["message"].upper():
            continue
        add("EXPLICIT_"+e["kind"].upper(),e["id"],e["process_id"],e["execution_id"],e["message"])
    for run in db.execute("SELECT * FROM executions WHERE status IN ('ABORTED','FAILED','ERROR') ORDER BY start_ts,id"):
        add("ABORTED_EXECUTION",run["end_event_id"] or run["start_event_id"],
            _process_of(db,run),run["id"],f"{run['name']} ended {run['status']}")
    for event in db.execute("SELECT * FROM events WHERE kind='end' AND upper(message) LIKE '%ABORTED%' ORDER BY ts,id"):
        paired=db.execute("""SELECT 1 FROM executions x JOIN events e ON e.id=x.end_event_id
           WHERE e.pm=? AND e.ts=? AND e.module=? AND e.message=? LIMIT 1""",
           (event["pm"],event["ts"],event["module"],event["message"])).fetchone()
        if not paired:
            add("ABORTED_END_UNPAIRED",event["id"],event["process_id"],event["execution_id"],
                "ABORTED End observed, matching Run not established")
    for run in db.execute("SELECT * FROM executions WHERE status IN ('OPEN','END_NOT_RECORDED') ORDER BY start_ts,id"):
        # OPEN at file end is right-censored; we cannot call it a missing End.
        if run["status"] == "END_NOT_RECORDED":
            add("END_NOT_RECORDED",run["start_event_id"],_process_of(db,run),run["id"],
                f"No End before next observed {run['kind']} Run")
        elif run["kind"] == "process":
            add("OPEN_AT_CAPTURE_END",run["start_event_id"],run["id"],run["id"],
                "Process Run has no End in the supplied capture; collection completeness is unknown")
    return incidents


def _process_of(db: sqlite3.Connection, run: sqlite3.Row) -> int | None:
    if run["kind"] == "process":
        return run["id"]
    row = db.execute("SELECT process_id FROM events WHERE id=?",(run["start_event_id"],)).fetchone()
    return row[0] if row else None
