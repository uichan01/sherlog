"""Conflicting generated regexes use source evidence, not rule recency or scores."""
import copy

from parsing.engine import parse_sample_lines
from parsing.models import ProcessType
from parsing.proposal_order import resolve_order
from parsing.proposal_templates import compile_templates
from test_profile_fields import candidate
from test_profile_repairs import sample


def conflict():
    rows=sample(['[PROC_A] ===> Run PROCESS recipe_A.rcp 15 mode.',
                 '[UNIT_A] ===> Run TASK arg mode.'])
    generic=dict(id='generic',regex=r'^\[(?P<submodule>\w+)\] ===> Run (?P<function>\w+) (?P<args>.+) mode\.$',
                 template='',event_type='function_run')
    specific=dict(id='specific',regex=r'^\[(?P<submodule>\w+)\] ===> Run PROCESS (?P<recipe>\S+) (?P<mode>\d+) mode\.$',
                  template='',event_type='process_run')
    profile=candidate([generic,specific],header=dict(regex=r'^\[(?P<ts>[^\]]+)\]\s*',ts_format='%Y-%m-%d %H:%M:%S'))
    profile.log_types[0].process_file_patterns=[r'^sequence\.log$']
    profile.log_types[0].process_type_map={'PROC_A':ProcessType.PROC}
    return rows,profile


def test_repaired_general_rule_cannot_reclaim_priority_over_valid_process_rule():
    rows,profile=conflict()
    original=copy.deepcopy(profile)
    compiled,checked,issues,order=resolve_order(profile,rows,{}, {})
    assert checked['complete'] and not issues
    assert order['precedence']==[dict(before='specific',after='generic',source_file=rows.block[0].source_file,line_no=1)]
    assert [rule.id for rule in compiled.log_types[0].rules]==['specific','generic']
    assert {r.id:r.regex for r in original.log_types[0].rules}=={r.id:r.regex for r in compiled.log_types[0].rules}
    # A subsequent repair may put the generic rule first again. Evidence order
    # must remain stable rather than depending on which rule was generated last.
    compiled.log_types[0].rules.reverse()
    compiled,checked,issues,_=resolve_order(compiled,rows,checked['protected'],{})
    assert checked['complete'] and not issues
    events=parse_sample_lines([(r.line_no,r.text) for r in rows.block],source_file=rows.block[0].source_file,
                              log_profile=compiled.log_types[0],profile_version=compiled.version_id)
    assert [event.event_type.value for event in events]==['process_run','function_run']


def test_no_compatible_alternative_does_not_invent_a_correct_rule():
    rows,profile=conflict()
    profile.log_types[0].rules=profile.log_types[0].rules[:1]
    _,checked,_,order=resolve_order(profile,rows,{}, {})
    assert not checked['complete']
    assert checked['problem_counts']['process_as_function']==1
    assert not order['precedence']


def test_rule_order_comparison_budget_keeps_failure_visible(monkeypatch):
    import parsing.proposal_order as module
    monkeypatch.setattr(module,'MAX_ORDER_CHECKS',0)
    rows,profile=conflict()
    _,checked,_,order=resolve_order(profile,rows,{}, {})
    assert order['limit_reached'] and order['checks']==0
    assert not checked['complete']


def test_templates_use_only_effective_first_matches():
    rows=sample(['BEGIN A','FINISH B'])
    profile=candidate([
        dict(id='begin',regex=r'^BEGIN (?P<value>\w+)$',template='',event_type='info'),
        dict(id='rest',regex=r'^(?:BEGIN|FINISH) (?P<value>\w+)$',template='',event_type='info')],
        header=dict(regex=r'^\[(?P<ts>[^\]]+)\]\s*',ts_format='%Y-%m-%d %H:%M:%S'))
    compiled,issues=compile_templates(profile,rows)
    assert not issues
    assert [rule.template for rule in compiled.log_types[0].rules]==['BEGIN <*>','FINISH <*>']
