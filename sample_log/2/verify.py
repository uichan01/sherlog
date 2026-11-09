"""Exercise isolated real parsing/job/baseline APIs. No external LLM calls or desktop changes."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend"), str(ROOT / "scripts")]
from check_toby_job_pipeline import server, checked, wait, pages
from parsing.profile import ParsingProfile
from parsing.engine import match_file, parse_file
from api.analysis_repository import AnalysisRepository
from api.toby_adapter import TobyStorageAdapter


def main():
    truth = json.loads((HERE / "truth.json").read_text(encoding="utf-8"))
    profile_data = json.loads((ROOT / "backend/parsing/profiles/dummy_etch.json").read_text(encoding="utf-8"))
    profile = ParsingProfile.model_validate(profile_data)
    counts = dict(files=0, events=0, not_ok=0)
    for path in sorted((HERE / "logs").rglob("*.log")):
        log_profile = next(p for p in profile.log_types if match_file(p, path.name))
        events, _ = parse_file(path, source_root=str(HERE / "logs"),
                               source_file=path.relative_to(HERE / "logs").as_posix(),
                               log_profile=log_profile, profile_version=profile.version_id, pm="Module1")
        counts["files"] += 1
        counts["events"] += len(events)
        bad = [e for e in events if e.parse_status != "ok"]
        counts["not_ok"] += len(bad)
        assert not bad, (path.name, [(e.event_id, e.parse_status) for e in bad[:3]])
    print(json.dumps(dict(parsing=counts)), flush=True)
    with tempfile.TemporaryDirectory(prefix="sherlog-sample2-") as tmp:
        output = Path(tmp)
        with server(output, None) as (client, runtime):
            settings = client.get("/api/settings")
            body = checked(settings)
            body.update(modules=[dict(module_id=None, equipment_id="SAMPLE-2", pm="Module1", aliases=["PM1"],
                                     root=dict(path_template=str(HERE / "logs" / "{날짜}" / "PM1"),
                                               source_type="SYNTHETIC", masking_scope="synthetic"),
                                     default_profile_version=None, default_baselines=[])],
                        alarm_roots={}, default_module_id=None)
            saved = checked(client.put("/api/settings", json=body, headers={"If-Match": settings.headers["etag"]}))
            module_id = saved["modules"][0]["module_id"]
            profile_data.update(name="sample2-verify", status="draft", source="manual")
            made = client.post("/api/profiles", json=dict(profile=profile_data))
            version = checked(made, 201)["profile_version"]
            validation = checked(client.post("/api/profiles/validate", params=dict(profile_version=version),
                headers={"If-Match": made.headers["etag"]}, json=dict(
                    selection=dict(module_id=module_id, target_date=truth["normal_day"]), allow_alarm_unavailable=True)))
            latest = client.get("/api/profiles/detail", params=dict(profile_version=version))
            checked(latest)
            checked(client.post("/api/profiles/approve", params=dict(profile_version=version),
                                headers={"If-Match": latest.headers["etag"]}))
            job_input = dict(module_id=module_id, target_date=truth["normal_day"], profile_version=version,
                             mode="full", allow_alarm_unavailable=True, baselines=[])
            accepted = client.post("/api/jobs", json=job_input)
            checked(accepted, 202)
            training = wait(client, accepted.headers["location"], output, "normal")
            procs = [p for p in pages(client, f'/api/jobs/{training["job_id"]}/executions') if p["execution_type"] == "process"]
            assert len(procs) == 5 and all(p["pairing_status"] == "paired" for p in procs), procs
            assert not list(pages(client, f'/api/jobs/{training["job_id"]}/incidents'))
            selection = dict(profile_version=version, module_id=module_id, recipe=truth["recipe"],
                process_type="PROC", samples=[dict(job_id=training["job_id"], execution_id=p["execution_id"],
                                                  included=True, reason=None) for p in procs])
            discovered = checked(client.post("/api/normal-baselines/parameters", json=selection))
            assert discovered["total_candidates"] == 20 and not discovered["truncated"]
            assert {c["key"] for c in discovered["candidates"]} == {c["item_key"] for c in truth["channels"]}
            assert all(c["selectable"] and c["sample_count"] == 5 for c in discovered["candidates"])
            requested_items = [dict(key=c["key"], occurrence=1, kind="parameter", unit=c["units"][0],
                                    range=dict(mode="percent", percent=5)) for c in discovered["candidates"]]
            requested_items += [dict(key="process", occurrence=1, kind="duration", unit="ms", range=dict(mode="percent", percent=5))]
            requested_items += [dict(key=f"step:{n}:Check{n:02d}", occurrence=1, kind="duration", unit="ms",
                                    range=dict(mode="percent", percent=5)) for n in range(1, 13)]
            baseline = checked(client.post("/api/normal-baselines", json=dict(**selection, items=requested_items)), 201)
            job_input.update(target_date=truth["target_day"], baselines=[dict(baseline_id=baseline["baseline_id"],
                             recipe=truth["recipe"], process_type="PROC")])
            accepted = client.post("/api/jobs", json=job_input)
            checked(accepted, 202)
            target = wait(client, accepted.headers["location"], output, "target")
            job_id = target["job_id"]
            target_procs = {p["execution_id"]: p for p in pages(client, f"/api/jobs/{job_id}/executions")
                            if p["execution_type"] == "process"}
            assert len(target_procs) == 4 and all(p["pairing_status"] == "paired" for p in target_procs.values())
            result = []
            for incident in pages(client, f"/api/jobs/{job_id}/incidents"):
                iid = incident["incident_id"]
                detail = checked(client.get(f'/api/jobs/{job_id}/incidents/{quote(iid, safe="")}'))
                metrics = detail["incident"]["metrics"]
                assert metrics["rule_id"] == "parameter_out_of_range", metrics
                process = target_procs[incident["execution_id"]]
                expected = next(r for r in truth["runs"] if r["start"] == process["start_ts"])
                assert len(metrics["items"]) == expected["expected_parameter_deviations"]
                actual_keys = {(i["item_key"], i["occurrence"]) for i in metrics["items"]}
                assert actual_keys == {(i["item_key"], i["occurrence"]) for i in expected["items"]}
                with runtime.database.reader() as u:
                    context = AnalysisRepository(runtime.database).context(u, job_id, iid, "explanation", 1000,
                                                                          defer_statistical=True)
                dry = TobyStorageAdapter(runtime.database).analyze(job_id, iid, dry_run=True)
                assert dry["initial_context"]["normal_source"] == baseline["baseline_id"]
                row = dict(case=expected["case"], start=process["start_ts"], parameter_items=len(metrics["items"]),
                           evidence_snapshot=len(context.evidence), deferred_evidence=context.deferred_evidence,
                           toby_input="dry_run_passed")
                result.append(row)
                print(json.dumps(row, default=str), flush=True)
            assert sorted(r["parameter_items"] for r in result) == [24, 30, 240]
            with runtime.database.reader() as u:
                invalid = u.scalar("SELECT count(*) FROM parsed_event WHERE parse_status != 'ok'")
                calls = u.scalar("SELECT count(*) FROM ai_analysis")
                assert invalid == 0 and calls == 0
            report = dict(profile=profile.version_id, parsing=counts, normal_processes=len(procs), target_processes=4,
                          baseline_items=len(baseline["items"]), baseline_parameter_items=20, range_percent=5,
                          automatically_discovered_parameters=discovered["total_candidates"],
                          incidents=result, normal_control_incidents=0, ai_calls=calls,
                          validation="actual isolated HTTP job/baseline APIs plus Toby dry-run; no LLM call")
            (HERE / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
            print("PASS: sample2 parsing, baseline, incidents and Toby input verified", flush=True)


if __name__ == "__main__":
    main()
