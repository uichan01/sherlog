"""Normal-only profiles must preserve previously unseen messages as unknown."""
import pytest

from parsing.engine import parse_sample_lines
from parsing.error_dictionary import ErrorCategory,ErrorDictionary,classify
from parsing.models import Level,ParseStatus
from parsing.profile import LogTypeProfile


def normal_only():
    return LogTypeProfile.model_validate(dict(log_type='submodule',file_patterns=[r'^.+\.log$'],
        header=dict(regex=r'^\[(?P<ts>[^\]]+)\]\[(?P<module>\w+)\]\[(?P<submodule>\w+)\] '
                          r'\((?P<code_level>\w+)\) ',ts_format='%Y-%m-%d %H:%M:%S'),
        rules=[dict(id='ready',regex=r'^Ready$',template='Ready',event_type='info')]))


@pytest.mark.parametrize('message,is_error_candidate',[
    ('ERROR : Previously unseen actuator failure',True),
    ('FATAL : New driver message code=917',True),
    ('Response pattern changed channel=X9',False),
])
def test_new_messages_keep_header_identity_and_raw_without_becoming_normal(message,is_error_candidate):
    prefix='[2026-11-04 10:00:00][PM_ALIAS][UNIT_X] (E) '
    events=parse_sample_lines([(1,prefix+'Ready'),(2,prefix+message)],source_file='unit.log',
        log_profile=normal_only(),profile_version='test-v1',pm_aliases={'PM_ALIAS':'CELL_A'})
    assert events[0].parse_status is ParseStatus.OK
    unknown=events[1]
    assert unknown.parse_status is ParseStatus.UNPARSED
    assert unknown.unparsed_reason=='no_rule_matched'
    assert unknown.ts=='2026-11-04T10:00:00.000' and unknown.pm=='CELL_A'
    assert unknown.submodule=='UNIT_X' and unknown.message==message
    assert unknown.event_type is None and unknown.level is None
    assert unknown.attrs['header_fields']==dict(ts='2026-11-04 10:00:00',module='PM_ALIAS',
                                               submodule='UNIT_X',code_level='E')
    assert unknown.line_no==2 and unknown.event_id.endswith('unit.log:2')
    dictionary=ErrorDictionary(name='test',version=1,status='draft',
        categories=[ErrorCategory(id='other',name='Other')],patterns=[])
    report=classify(events,dictionary)
    assert bool(report.candidates)==is_error_candidate
    assert not report.known and not report.new  # Candidate is not confirmed error.


def test_unknown_message_keeps_pm_mismatch_and_does_not_invent_header_fields():
    raw='[2026-11-04 10:00:00][OTHER_PM][UNIT_X] (I) New message'
    event=parse_sample_lines([(3,raw)],source_file='unit.log',log_profile=normal_only(),
                             profile_version='test-v1',pm='CELL_A')[0]
    assert event.pm=='CELL_A'
    assert event.unparsed_reason=='pm_mismatch,no_rule_matched'
    broken=parse_sample_lines([(4,'entirely different header')],source_file='unit.log',
        log_profile=normal_only(),profile_version='test-v1')[0]
    assert broken.parse_status is ParseStatus.UNPARSED and broken.ts is None
    assert broken.message=='entirely different header' and not broken.attrs


def test_general_error_frame_accepts_new_body_without_enumerating_error_sentences():
    from parsing.profile import MessageRule
    profile=normal_only()
    profile.rules.append(MessageRule(id='explicit_error',regex=r'^ERROR\s*:\s*(?P<error>.+)$',
        template='ERROR : <*>',event_type='error',level='ERROR'))
    message='ERROR : Brand new controller response code=733'
    event=parse_sample_lines([(9,'[2026-11-04 10:00:00][CELL_A][UNIT_X] (E) '+message)],
                             source_file='unit.log',log_profile=profile,profile_version='test-v2')[0]
    assert event.parse_status is ParseStatus.OK and event.event_type.value=='error'
    assert event.attrs['error']=='Brand new controller response code=733'
    dictionary=ErrorDictionary(name='test',version=1,status='draft',
        categories=[ErrorCategory(id='other',name='Other')],patterns=[])
    report=classify([event],dictionary)
    assert report.total==1 and len(report.new)==1 and not report.candidates


def test_unknown_body_with_explicit_header_error_level_remains_a_candidate_without_error_words():
    profile=normal_only()
    profile.level_group='code_level'
    profile.level_map={'E':Level.ERROR}
    raw='[2026-11-04 10:00:00][CELL_A][UNIT_X] (E) Controller response delayed'
    event=parse_sample_lines([(7,raw)],source_file='unit.log',log_profile=profile,profile_version='test-v1')[0]
    assert event.parse_status is ParseStatus.UNPARSED and event.level is None
    assert event.attrs['observed_header_level']=='ERROR'
    dictionary=ErrorDictionary(name='test',version=1,status='draft',
        categories=[ErrorCategory(id='other',name='Other')],patterns=[])
    report=classify([event],dictionary)
    assert len(report.candidates)==1 and report.candidates[0].reason=='log_level'
    assert report.candidates[0].event_ids==[event.event_id] and report.total==0
