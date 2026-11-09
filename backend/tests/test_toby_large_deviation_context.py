"""Toby admission defers large raw evidence, while guarding its full identity."""
import json

import pytest

from api.analysis_repository import AnalysisRepository
from api.catalog_paging import digest
from api.errors import ApiError
from test_analyses_api import prepared
from test_profiles_api import running
from test_executions_api import event


def test_over_1000_statistical_refs_deferred_only_for_toby_and_all_hashed(prepared):
    _,runtime,_=prepared
    # Use the schema's actual statistical candidate kind, independent of UI labels.
    from ai.toby.native_bridge import RECORDED_RULES
    def seed(unit):
        kind=RECORDED_RULES['parameter_out_of_range'][0]
        unit.execute("UPDATE incident SET candidate_type=?,metrics_json=? WHERE incident_id='i1'",
            (kind,json.dumps(dict(rule_id='parameter_out_of_range',items=[]))))
        for _ in range(1100):
            eid=event(unit,owner='p1')
            unit.execute("INSERT INTO incident_evidence VALUES ('j1','i1',?,'comparison')",(eid,))
    runtime.database.write(seed)
    repo=AnalysisRepository(runtime.database)
    with runtime.database.reader() as unit:
        with pytest.raises(ApiError) as error:
            repo.context(unit,'j1','i1','explanation',1000)
        assert error.value.code=='EVIDENCE_TOO_LARGE'
        context=repo.context(unit,'j1','i1','explanation',1000,defer_statistical=True)
    assert len(context.evidence)==128
    assert context.deferred_evidence['total_rows']==1101
    selected={row.record.event.event_id for row in context.evidence}
    with runtime.database.reader() as unit:
        others=unit.fetchall("SELECT event_id FROM incident_evidence WHERE incident_id='i1'")
    omitted=next(row['event_id'] for row in others if row['event_id'] not in selected)
    runtime.database.write(lambda unit:unit.execute("UPDATE parsed_event SET message='changed' WHERE event_id=?",(omitted,)))
    with runtime.database.reader() as unit:
        changed=repo.context(unit,'j1','i1','explanation',1000,defer_statistical=True)
    assert context.evidence==changed.evidence
    assert digest(context.model_dump())!=digest(changed.model_dump())


@pytest.mark.parametrize('change_omitted', [False, True])
def test_deferred_snapshot_uses_same_policy_when_publishing(prepared, change_omitted):
    """A large incident must not fail publication just because admission paged it."""
    import asyncio
    from api.toby_provider import TobyPlan
    from api.analysis_models import AnalysisResponse
    from test_analyses_api import Provider
    _, runtime, _ = prepared
    def seed(unit):
        unit.execute("UPDATE incident SET candidate_type='parameter',metrics_json=? WHERE incident_id='i1'",
                     (json.dumps(dict(rule_id='parameter_out_of_range',items=[])),))
        for _ in range(130):
            eid=event(unit,owner='p1')
            unit.execute("INSERT INTO incident_evidence VALUES ('j1','i1',?,'comparison')",(eid,))
    runtime.database.write(seed)
    repo=AnalysisRepository(runtime.database)
    with runtime.database.reader() as unit:
        context=repo.context(unit,'j1','i1','explanation',1000,defer_statistical=True)
    plan=TobyPlan(model='synthetic',prompt_version='synthetic',context_version='evidence-v1',
                  tokenizer_version='synthetic',rounds=10)
    saved=runtime.database.write(lambda unit:repo.insert(unit,context,plan,1000))
    if change_omitted:
        selected={row.record.event.event_id for row in context.evidence}
        with runtime.database.reader() as unit:
            rows=unit.fetchall("SELECT event_id FROM incident_evidence WHERE incident_id='i1'")
        eid=next(row['event_id'] for row in rows if row['event_id'] not in selected)
        runtime.database.write(lambda unit:unit.execute("UPDATE parsed_event SET message='changed' WHERE event_id=?",(eid,)))
    response=AnalysisResponse.model_validate(asyncio.run(Provider().generate(context,plan)))
    validation={key:'passed' for key in ('schema','citations','numbers','claims')}
    asyncio.run(repo.finish(context,saved.analysis_id,'completed',response=response,validation=validation))
    with runtime.database.reader() as unit:
        row=unit.fetchone('SELECT status,error_message FROM ai_analysis WHERE analysis_id=?',(saved.analysis_id,))
    assert row['status']==('failed' if change_omitted else 'completed')
    assert row['error_message']==('SOURCE_CHANGED' if change_omitted else None)
