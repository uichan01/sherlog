from analysis.hierarchy import Segment, build_hierarchy
from analysis.pipeline import Event, analyze


def event(n, typ, message, *, parse_status='ok', ts=True):
    return Event(str(n),'submodule','PM1',f'2026-11-09T10:00:{n:02d}.000' if ts else None,
                 'FNC_PROC','PROCESS',None,typ,'PROC','INFO',message,{},(),parse_status)


def test_real_missing_end_and_unread_end_have_distinct_quality():
    start=event(1,'process_run','Run PROCESS')
    unknown=event(2,None,'Unrecognized terminal message',parse_status='unparsed',ts=False)
    good=analyze([Segment([start,event(2,None,'Waiting')],True)],rules_version='test',alarm_observed=False)
    bad=analyze([Segment([start,unknown],True)],rules_version='test',alarm_observed=False)
    a=next(x for x in good.incidents if x.metrics['rule_id']=='missing_end')
    b=next(x for x in bad.incidents if x.metrics['rule_id']=='missing_end')
    assert 'parsing_quality' not in a.metrics
    assert b.metrics['parsing_quality']['incomplete_rows']==1
    assert b.metrics['parsing_quality']['end_absence_confirmed'] is False
    assert b.metrics['review_required'] is True
    assert ('2','related') in b.evidence


def test_unread_line_in_earlier_run_does_not_taint_following_run():
    events=[event(1,'process_run','Run'),event(2,None,'Unknown',parse_status='partial'),
            event(3,'process_end','End'),event(4,'process_run','Run'),event(5,None,'Waiting')]
    hierarchy=build_hierarchy([Segment(events,True)])
    runs=[x for x in hierarchy.executions if x.execution_type=='process']
    assert runs[0].metrics['parsing_quality']['incomplete_rows']==1
    assert 'parsing_quality' not in runs[1].metrics


def test_capture_range_cut_does_not_turn_into_proven_missing_end():
    hierarchy=build_hierarchy([Segment([event(1,'process_run','Run'),event(2,None,'Unknown',parse_status='unparsed')],False)])
    assert hierarchy.executions[0].pairing_status=='range_cut'
    assert hierarchy.executions[0].metrics['parsing_quality']
