"""Read-only investigation tools backed by parsed SQLite events.

No fixture labels, target Step, answer event, or precomputed scenario action is
accepted. Candidate scores only order observed facts; they are not causality.
"""
from __future__ import annotations

from collections import Counter
import json
import sqlite3

from .normal_baseline import metric_index, template_index

PAGE = 20


def event_dict(row: sqlite3.Row) -> dict:
    return {"id":row["id"],"ts":row["ts"],"pm":row["pm"],"module":row["module"],
            "kind":row["kind"],"message":row["message"],"process_id":row["process_id"],
            "step_id":row["step_id"],"execution_id":row["execution_id"],
            "association":row["association"],"source_file":row["source_file"],
            "source_line":row["source_line"]}


class InvestigationTools:
    def __init__(self, db: sqlite3.Connection, incident: dict, normal: dict):
        self.db,self.incident,self.normal = db,incident,normal
        self.anchor = db.execute("SELECT * FROM events WHERE id=?",(incident["anchor_event_id"],)).fetchone()
        if self.anchor is None:
            raise ValueError("unknown incident anchor")
        self.visible = {self.anchor["id"]}
        self.metric_refs = metric_index(normal)
        self.template_refs = template_index(normal)
        self.template_groups={(k[0],k[1],k[2]) for k in self.template_refs}
        self.allowed_pages=set()

    @property
    def process_id(self):
        return self.incident["process_id"]

    def _process_recipe(self) -> str | None:
        if self.process_id is None:
            return None
        row=self.db.execute("SELECT recipe FROM executions WHERE id=?",(self.process_id,)).fetchone()
        return row[0] if row else None

    def _step_name(self, eid: int | None) -> str:
        if eid is None:
            return "PROCESS"
        row=self.db.execute("SELECT name FROM executions WHERE id=?",(eid,)).fetchone()
        return row[0] if row else "PROCESS"

    def normal_comparisons(self, event) -> list[dict]:
        """Compare a raw event with its own recipe/Step, never its parent's Step.

        A selected sample range is a reference, not a hardware alarm limit.
        Unknown or undersampled references produce no numeric judgment.
        """
        process = self.db.execute("SELECT recipe FROM executions WHERE id=?",
                                  (event["process_id"],)).fetchone()
        recipe = process[0] if process else None
        step = self._step_name(event["step_id"])
        output = []
        for reading in self.db.execute("SELECT metric,value,unit FROM readings WHERE event_id=?",
                                       (event["id"],)):
            ref = self.metric_refs.get((recipe, step, event["module"], reading["metric"], reading["unit"]))
            if ref is None or ref["sample_count"] < 5:
                continue
            output.append(dict(event_id=event["id"], recipe=recipe, step=step,
                               step_id=event["step_id"], module=event["module"],
                               metric=reading["metric"], unit=reading["unit"], value=reading["value"],
                               normal_min=ref["min"], normal_max=ref["max"], sample_count=ref["sample_count"],
                               outside_normal_range=not ref["min"] <= reading["value"] <= ref["max"],
                               basis="selected_normal_raw_sample_range_not_approved_function_mean_or_fault_confirmation"))
        return output

    def _rank(self, event: sqlite3.Row, counts: Counter) -> tuple[int,list[str]]:
        score=0
        why=[]
        if event["kind"] in ("error","alarm"):
            score+=5; why.append("explicit_log_signal")
        if event["kind"]=="warning":
            score+=2; why.append("warning_or_retry")
        if event["kind"]=="end" and "ABORTED" in event["message"].upper():
            score+=4; why.append("observed_abort")
        recipe=self._process_recipe()
        step=self._step_name(event["step_id"])
        template_key=(recipe,step,event["module"],event["template"])
        if ((recipe,step,event["module"]) in self.template_groups
                and template_key not in self.template_refs
                and event["kind"] not in ("run","end","step_start")):
            score+=2; why.append("not_in_selected_normal_corpus")
        if counts[(event["module"],event["template"])]<=2 and event["kind"] not in ("run","end","step_start"):
            score+=1; why.append("rare_in_query")
        measurements=self.db.execute("SELECT metric,value,unit FROM readings WHERE event_id=?",(event["id"],))
        for m in measurements:
            ref=self.metric_refs.get((recipe,step,event["module"],m["metric"],m["unit"]))
            if ref and ref["sample_count"]>=5 and not ref["min"]<=m["value"]<=ref["max"]:
                score+=3; why.append(f"outside_normal_sample:{m['metric']}")
        return score,why

    def _page(self, rows: list[sqlite3.Row], cursor: int, *, summary: dict,
              priority_event_ids: list[int] = ()) -> dict:
        if not isinstance(cursor,int) or not 0<=cursor<=10000:
            raise ValueError("invalid cursor")
        counts=Counter((e["module"],e["template"]) for e in rows)
        priority = {eid: index for index, eid in enumerate(priority_event_ids)}
        ranked=[]
        for e in rows:
            score,why=self._rank(e,counts)
            if e['id'] in priority:
                why.append('parameter_history_checkpoint')
            if score or e['id'] in priority:
                ranked.append((score,e,why))
        ranked.sort(key=lambda item:(priority.get(item[1]['id'], len(priority)),
                                     -item[0],item[1]["ts"],item[1]["id"]))
        start=cursor*PAGE
        chosen=ranked[start:start+PAGE]
        self.visible.update(e["id"] for _,e,_ in chosen)
        return {"summary":{**summary,"rows_scanned":len(rows),"candidate_count":len(ranked),
                                  "raw_count":len(chosen),"cursor":cursor,
                                  "next_cursor":cursor+1 if start+PAGE<len(ranked) else None},
                "raw_events":[{**event_dict(e),"selection_reasons":why} for _,e,why in chosen]}

    def initial(self) -> dict:
        execution=[]
        if self.process_id is not None:
            execution=[dict(r) for r in self.db.execute("""WITH RECURSIVE tree(id) AS
                (SELECT ? UNION ALL SELECT e.id FROM executions e JOIN tree t ON e.parent_id=t.id)
                SELECT e.id,e.parent_id,e.kind,e.module,e.name,e.status,e.start_ts,e.end_ts,
                e.start_event_id,e.end_event_id FROM executions e JOIN tree t ON e.id=t.id
                ORDER BY e.start_ts,e.id LIMIT 200""",(self.process_id,))]
        elif self.incident.get("execution_id") is not None:
            execution=[dict(r) for r in self.db.execute("""SELECT id,parent_id,kind,module,name,status,
                start_ts,end_ts,start_event_id,end_event_id FROM executions WHERE id=?""",
                (self.incident["execution_id"],))]
        start_id=execution[0]["start_event_id"] if execution else self.anchor["id"]
        end_id=execution[0]["end_event_id"] if execution else self.anchor["id"]
        boundary=[event_dict(r) for r in self.db.execute("""SELECT * FROM events WHERE pm=?
          AND (process_id=? OR id IN (?,?,?)) AND kind IN ('run','end','step_start','alarm')
          ORDER BY ts,id LIMIT 80""",(self.anchor["pm"],self.process_id,self.anchor["id"],start_id,end_id))]
        self.visible.update(e["id"] for e in boundary)
        from .input_quality import read_quality, read_parsing_quality
        quality = read_quality(self.db)
        return {**({'input_quality':quality} if quality else {}),
                **({'parsing_quality': read_parsing_quality(self.db)} if read_parsing_quality(self.db) else {}),
                "verified_input_conditions": {
                    "unpositioned_event_count": quality.get('unpositioned_count', 0) if quality else 0,
                    "pairing_disagreement": self.incident.get('selected_rule_observation', {}).get('native_pairing_disagreement'),
                    "restricted_retrieval_scope": self.incident.get('retrieval_scope'),
                    "approved_statistics_available": bool(self.normal.get('approved_statistics')),
                    "normal_raw_status": self.normal.get('native_sample_status', 'available' if self.normal.get('source') else 'unavailable'),
                },
                "incident":self.incident,"anchor":event_dict(self.anchor),
                "execution_graph":execution,"boundary_events":boundary,
                "graph_truncated":len(execution)==200,"boundaries_truncated":len(boundary)==80,
                "normal_source":self.normal.get("source"),
                "normal_reference_status": self.normal.get('native_sample_status', 'available' if self.normal.get('source') else 'unavailable'),
                "approved_normal_statistics": self.normal.get('approved_statistics', [])[:12],
                "approved_statistics_limited": len(self.normal.get('approved_statistics', [])) > 12,
                "normal_comparison_semantics": self.normal.get('comparison_semantics'),
                "normal_source_policy":self.normal.get("source_policy")}

    def call(self, tool: str, **args) -> dict:
        allowed = {
            'get_process_inventory': {'cursor'},
            'get_execution_context': {'execution_id', 'relation', 'cursor'},
            'get_events_around': {'event_id', 'before_seconds', 'after_seconds', 'cursor'},
            'get_normal_comparison': {'execution_id', 'cursor'},
            'get_parameter_history': {'module', 'metric', 'cursor'},
            'open_events': {'event_ids'},
        }
        if not isinstance(tool, str) or tool not in allowed:
            raise ValueError('unknown tool')
        if set(args) - allowed[tool]:
            raise ValueError('unsupported tool arguments')
        for key in ('execution_id', 'event_id', 'cursor', 'before_seconds', 'after_seconds'):
            if key in args and (type(args[key]) is not int or args[key] < 0):
                raise ValueError(f'{key} must be a nonnegative integer')
        for key in ('relation', 'module', 'metric'):
            if key in args and (not isinstance(args[key], str) or not 1 <= len(args[key]) <= 200):
                raise ValueError(f'{key} must be a nonempty bounded string')
        cursor=args.get("cursor",0)
        signature=json.dumps({"tool":tool,"args":{k:v for k,v in args.items() if k!="cursor"}},
                             sort_keys=True,ensure_ascii=False)
        corrected=None
        if cursor!=0 and (signature,cursor) not in self.allowed_pages:
            corrected=cursor
            args["cursor"]=0
        result=self._execute(tool,**args)
        if corrected is not None:
            result.setdefault("summary",{})["cursor_corrected_from"]=corrected
        next_cursor=result.get("summary",{}).get("next_cursor")
        if next_cursor is not None:
            self.allowed_pages.add((signature,next_cursor))
        return result

    def _execute(self, tool: str, **args) -> dict:
        cursor=args.get("cursor",0)
        if tool=="get_process_inventory":
            if self.process_id is None:
                return {"summary":{"reason":"process_not_attributed"},"raw_events":[]}
            rows=self.db.execute("SELECT * FROM events WHERE process_id=? ORDER BY ts,id",(self.process_id,)).fetchall()
            observed_metrics=[dict(m) for m in self.db.execute("""SELECT e.module,r.metric,r.unit,
               coalesce(s.name,'PROCESS') AS step,count(*) AS n,min(r.value) AS current_min,
               max(r.value) AS current_max FROM readings r JOIN events e ON e.id=r.event_id
               LEFT JOIN executions s ON s.id=e.step_id WHERE e.process_id=?
               GROUP BY e.module,r.metric,r.unit,step ORDER BY e.module,r.metric,step LIMIT 50""",
               (self.process_id,))]
            return self._page(rows,cursor,summary={"scope":"observed_process","process_id":self.process_id,
                "modules":dict(Counter(r["module"] for r in rows)),
                "kinds":dict(Counter(r["kind"] for r in rows)),
                "observed_metrics":observed_metrics,
                "metric_catalog_limited":len(observed_metrics)==50})
        if tool=="get_execution_context":
            eid=args.get("execution_id")
            execution=self.db.execute("SELECT * FROM executions WHERE id=?",(eid,)).fetchone()
            if execution is None or execution["pm"]!=self.anchor["pm"]:
                raise ValueError("unknown or out-of-PM execution")
            if self.process_id is not None and eid!=self.process_id:
                source=self.db.execute("SELECT process_id FROM events WHERE id=?",(execution["start_event_id"],)).fetchone()
                if source is None or source[0]!=self.process_id:
                    raise ValueError("execution outside incident process")
            relation=args.get("relation","self")
            if relation not in ("self","parents_children"):
                raise ValueError("invalid relation")
            ids={eid}
            if relation=="parents_children":
                if execution["parent_id"]: ids.add(execution["parent_id"])
                ids.update(x[0] for x in self.db.execute("SELECT id FROM executions WHERE parent_id=?",(eid,)))
            placeholders=",".join("?" for _ in ids)
            rows=self.db.execute(f"SELECT * FROM events WHERE execution_id IN ({placeholders}) ORDER BY ts,id",tuple(ids)).fetchall()
            return self._page(rows,cursor,summary={"execution_ids":sorted(ids),"relation":relation,
                "execution_boundaries":[dict(self.db.execute("SELECT id,kind,name,module,status,start_event_id,end_event_id,start_ts,end_ts,edge_basis FROM executions WHERE id=?",(i,)).fetchone()) for i in sorted(ids)]})
        if tool=="get_events_around":
            event_id=args.get("event_id")
            if event_id not in self.visible:
                raise ValueError("event ID not yet visible")
            anchor=self.db.execute("SELECT * FROM events WHERE id=?",(event_id,)).fetchone()
            before,after=args.get("before_seconds",60),args.get("after_seconds",10)
            if type(before)!=int or type(after)!=int or not 0<=before<=600 or not 0<=after<=120:
                raise ValueError("invalid time window")
            from datetime import datetime,timedelta
            start=(datetime.fromisoformat(anchor["ts"])-timedelta(seconds=before)).isoformat()
            end=(datetime.fromisoformat(anchor["ts"])+timedelta(seconds=after)).isoformat()
            rows=self.db.execute("SELECT * FROM events WHERE pm=? AND ts BETWEEN ? AND ? ORDER BY ts,id",
                (self.anchor["pm"],start,end)).fetchall()
            return self._page(rows,cursor,summary={"scope":"same_pm_time_window","start":start,"end":end,
                "includes_other_processes":True})
        if tool=="get_normal_comparison":
            eid=args.get("execution_id")
            execution=self.db.execute("SELECT * FROM executions WHERE id=?",(eid,)).fetchone()
            if execution is None or execution["pm"]!=self.anchor["pm"]:
                raise ValueError("unknown execution")
            column={'process': 'process_id', 'step': 'step_id'}.get(execution['kind'], 'execution_id')
            rows=self.db.execute(f"SELECT e.* FROM events e WHERE e.{column}=? ORDER BY e.ts,e.id",(eid,)).fetchall()
            recipe=execution["recipe"] or self._process_recipe()
            steps=sorted({self._step_name(e["step_id"]) for e in rows})
            deviations=[]
            for e in rows:
                step=self._step_name(e["step_id"])
                key=(recipe,step,e["module"],e["template"])
                if ((recipe,step,e["module"]) in self.template_groups
                        and key not in self.template_refs
                        and e["kind"] not in ("run","end","step_start")):
                    deviations.append({"event_id":e["id"],"type":"template_absent_in_selected_normal",
                                       "recipe":recipe,"step":step,"step_id":e["step_id"]})
                deviations.extend(dict(comparison, type="outside_normal_sample_range")
                                  for comparison in self.normal_comparisons(e)
                                  if comparison["outside_normal_range"])
            start=cursor*PAGE
            page=deviations[start:start+PAGE]
            # An approved baseline belongs to the selected Process. A different
            # execution found through time search must not inherit its ranges.
            in_scope = (self.process_id is not None and recipe == self.normal.get('approved_recipe')
                        and (eid == self.process_id or bool(rows) and all(e['process_id'] == self.process_id for e in rows)))
            approved = self.normal.get('approved_statistics', []) if in_scope else []
            self.visible.update(x["event_id"] for x in page)
            return {"summary":{"execution_id":eid,"recipe":recipe,
                "step":steps[0] if len(steps)==1 else None,"steps":steps,
                "reference_selection":"each_event_recipe_and_step",
                "normal_source":self.normal.get("source"),"rows_scanned":len(rows),
                "approved_statistics": approved[start:start+PAGE],
                "approved_statistics_scope": 'selected_process' if in_scope else 'not_applicable_to_requested_execution',
                "approved_recipe": self.normal.get('approved_recipe'),
                "approved_process_type": self.normal.get('approved_process_type'),
                "comparison_semantics": self.normal.get('comparison_semantics'),
                "native_sample_status": self.normal.get('native_sample_status'),
                "deviation_count":len(deviations),"cursor":cursor,
                "next_cursor":cursor+1 if start+PAGE<max(len(deviations), len(approved)) else None},
                "deviations":page,
                "raw_events":[event_dict(self.db.execute("SELECT * FROM events WHERE id=?",(x["event_id"],)).fetchone())
                              for x in page]}
        if tool=="get_parameter_history":
            metric,module=args.get("metric"),args.get("module")
            if not isinstance(metric,str) or not isinstance(module,str):
                raise ValueError("metric and module required")
            if self.process_id is None:
                from datetime import datetime,timedelta
                start=(datetime.fromisoformat(self.anchor["ts"])-timedelta(minutes=10)).isoformat()
                end=(datetime.fromisoformat(self.anchor["ts"])+timedelta(minutes=2)).isoformat()
                rows=self.db.execute("""SELECT e.* FROM readings r JOIN events e ON e.id=r.event_id
                    WHERE e.pm=? AND e.module=? AND r.metric=? AND e.ts BETWEEN ? AND ? ORDER BY e.ts,e.id""",
                    (self.anchor["pm"],module,metric,start,end)).fetchall()
                scope="same_pm_time_window_without_process_attribution"
            else:
                rows=self.db.execute("""SELECT e.* FROM readings r JOIN events e ON e.id=r.event_id
                    WHERE e.pm=? AND e.module=? AND r.metric=? AND e.process_id=? ORDER BY e.ts,e.id""",
                    (self.anchor["pm"],module,metric,self.process_id)).fetchall()
                scope="observed_process"
            from .parameter_history import summarize_history
            rows = list({row['id']: row for row in rows}.values())
            history, checkpoints = summarize_history(self, rows, metric, module, scope)
            # These IDs denote summarized records; open_events may retrieve
            # their raw messages, but summaries alone are not valid citations.
            self.visible.update(checkpoints)
            # Recovery markers do not necessarily contain a numeric reading.
            # Include their raw rows when they define a summarized boundary.
            row_ids = {row['id'] for row in rows}
            rows = [*rows, *[row for eid in checkpoints if eid not in row_ids
                             if (row := self.db.execute('SELECT * FROM events WHERE id=?', (eid,)).fetchone())]]
            result = self._page(rows,cursor,summary={"module":module,"metric":metric,"scope":scope,
                                "parameter_history":history}, priority_event_ids=checkpoints)
            result['normal_comparisons'] = [comparison for row in result['raw_events']
                                             for comparison in self.normal_comparisons(row)]
            return result
        if tool=="open_events":
            ids=args.get("event_ids")
            if not isinstance(ids,list) or not 1<=len(ids)<=8 or any(type(i)!=int or i not in self.visible for i in ids):
                raise ValueError("request 1..8 previously visible event IDs")
            return {"summary":{"requested":len(ids)},"raw_events":[event_dict(self.db.execute("SELECT * FROM events WHERE id=?",(i,)).fetchone()) for i in ids]}
        raise ValueError(f"unknown tool: {tool}")
