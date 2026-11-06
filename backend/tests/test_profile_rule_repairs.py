"""Structural source repairs are generic, explicit, and never skip validation."""
from parsing.engine import parse_sample_lines
from parsing.proposal_rule_repairs import identifier_capture,repair_supported_rules,prepare_source_rules,preserve_unbound_parameters
from parsing.proposal_templates import compile_templates
from parsing.proposal_validation import check_sample
from test_profile_fields import candidate
from test_profile_repairs import sample

HEADER=dict(regex=r'^\[(?P<ts>[^\]]+)\]\s*',ts_format='%Y-%m-%d %H:%M:%S')


def run(rows,rule,rule_messages=None):
    profile=candidate([rule],header=HEADER)
    compiled,issues=compile_templates(profile,rows)
    checked=check_sample(rows,compiled)
    fixed,repairs=repair_supported_rules(compiled,{**checked,'issues':checked['issues']+issues},rule_messages)
    compiled,issues=compile_templates(fixed,rows)
    checked=check_sample(rows,compiled)
    return compiled,checked,issues,repairs


def test_source_function_grammar_preserves_identifiers_and_role():
    rows=sample(['[UNIT_A] Run JOB44 mode.','[UNIT_A] Run JOB45 mode.'])
    rule=dict(id='job',regex=r'^\[(?P<submodule>UNIT_\w+)\] Run (?P<function>JOB\d+) mode\.$',
              template='',event_type='function_run')
    profile,checked,issues,repairs=run(rows,rule)
    assert repairs and checked['complete'] and not issues
    varied=sample(['[OTHER_UNIT] Run ENTIRELY_DIFFERENT mode.'])
    assert check_sample(varied,profile)['complete']
    regex=profile.log_types[0].rules[0].regex
    import re
    assert not re.match(regex,'[UNIT_A] Run PROCESS recipe.rcp mode.')
    assert not re.match(regex,'JOB44 failed')
    assert 'JOB' not in regex and 'UNIT_' not in regex


def test_scalar_full_label_and_optional_unit_are_preserved_without_guessing_a_module():
    rows=sample(['device_x Voltage : 71.0','device_y Voltage : 72.5 V'])
    rule=dict(id='voltage',regex=r'^(?P<submodule>\w+) Voltage : (?P<param_value>[\d.]+)(?: (?P<param_unit>\w+))?$',
              template='',event_type='param',param_name='Voltage')
    profile,checked,issues,repairs=run(rows,rule)
    assert repairs and checked['complete'] and not issues
    events=parse_sample_lines([(r.line_no,r.text) for r in rows.block],source_file=rows.block[0].source_file,
                              log_profile=profile.log_types[0],profile_version=profile.version_id)
    assert [e.params[0].name for e in events]==['device_x Voltage','device_y Voltage']
    assert [e.params[0].unit for e in events]==[None,'V']
    assert all(e.submodule is None for e in events)


def test_observed_numeric_assignment_cannot_remain_an_info_record():
    rows=sample(['Signal = 7.5 [mV]'])
    rule=dict(id='note',regex=r'^(?P<text>.+)$',template='',event_type='info')
    _,checked,issues,repairs=run(rows,rule)
    assert repairs and checked['complete'] and not issues
    assert checked['examples'][0]['captured']['params'][0]['value']==7.5
    assert checked['examples'][0]['captured']['params'][0]['unit']=='mV'


def test_explicit_error_repair_requires_a_source_marker():
    rule=dict(id='error',regex=r'^(?P<text>.+)$',template='',event_type='info')
    profile,checked,issues,repairs=run(sample(['ERROR : Actuator stopped']),rule)
    assert repairs and checked['complete'] and not issues
    assert profile.log_types[0].rules[0].event_type.value=='error'
    _,checked,_,repairs=run(sample(['Operator wrote an error explanation']),rule)
    assert not repairs


def test_nested_named_fields_are_not_erased_by_identifier_repair():
    regex=r'^(?P<function>JOB(?P<revision>\d+))$'
    assert identifier_capture(regex,'function')==regex
    guarded=r'^(?P<function>(?!PROCESS\b)\w+)$'
    assert identifier_capture(guarded,'function')==guarded


def test_unmatched_unknown_layout_does_not_receive_an_invented_rule():
    profile=candidate([dict(id='known',regex=r'^KNOWN$',template='KNOWN',event_type='info')],header=HEADER)
    rows=sample(['UNKNOWN FORMAT'])
    checked=check_sample(rows,profile)
    repaired,repairs=repair_supported_rules(profile,checked)
    assert repaired==profile and not repairs
    assert not checked['complete']


def test_string_assignment_is_not_an_execution_start():
    rule=dict(id='metadata',regex=r'^configuration : (?P<recipe>\S+)$',template='',event_type='process_run')
    profile,checked,issues,repairs=run(sample(['configuration : MODE_A']),rule)
    assert repairs and checked['complete'] and not issues
    assert profile.log_types[0].rules[0].event_type.value=='info'
    assert checked['examples'][0]['captured']['attrs']==dict(field_name='configuration',field_value='MODE_A')


def test_success_word_outside_process_files_is_not_a_process_result():
    rows=sample(['Retry SUCCESS.'],kind='submodule')
    rule=dict(id='retry',regex=r'^Retry (?P<status>SUCCESS)\.$',template='',event_type='process_result')
    profile=candidate([rule],header=HEADER,kind='submodule')
    profile.log_types[0].process_file_patterns=[r'^proc\.log$']
    compiled,issues=compile_templates(profile,rows)
    checked=check_sample(rows,compiled)
    assert 'missing_process_file_pattern' in checked['issues'][0]['problems']
    location=dict(source_file=rows.block[0].source_file,line_no=rows.block[0].line_no)
    fixed,repairs=repair_supported_rules(compiled,{**checked,'issues':checked['issues']+issues},
        {'retry':['Retry SUCCESS.']},None,{'retry':[location]})
    fixed,issues=compile_templates(fixed,rows)
    assert repairs and not issues
    assert fixed.log_types[0].rules[0].event_type.value=='info'
    assert check_sample(rows,fixed)['complete']


def test_nonprocess_result_repair_works_when_file_owner_supplies_submodule():
    rows=sample(['Retry SUCCESS.'],kind='submodule')
    rule=dict(id='retry',regex=r'^Retry (?P<status>SUCCESS)\.$',template='',event_type='process_result')
    profile=candidate([rule],header=HEADER,kind='submodule')
    profile.log_types[0].process_file_patterns=[r'^proc\.log$']
    checked=check_sample(rows,profile)
    assert 'process_type_unknown' in checked['issues'][0]['problems']
    issue={**checked['issues'][0],
        'problems':['missing_process_file_pattern','process_type_unknown']}
    location=dict(source_file=rows.block[0].source_file,line_no=rows.block[0].line_no)
    fixed,repairs=repair_supported_rules(profile,{**checked,'issues':[issue]},
        {'retry':['Retry SUCCESS.']},None,{'retry':[location]})
    assert repairs and fixed.log_types[0].rules[0].event_type.value=='info'


def test_status_message_without_end_marker_does_not_create_orphan_function_end():
    rows=sample(['[UNIT_A] TempChk => Disabled!'],kind='submodule')
    rule=dict(id='state',regex=r'^\[(?P<submodule>[A-Za-z_]\w*)\] (?P<function>[A-Za-z_]\w*) => (?P<status>Disabled)!$',
              template='',event_type='function_end')
    profile=candidate([rule],header=HEADER,kind='submodule')
    compiled,_=compile_templates(profile,rows)
    checked=check_sample(rows,compiled)
    assert 'wrong_role:function_end_without_terminal_marker' in checked['issues'][0]['problems']
    location=dict(source_file=rows.block[0].source_file,line_no=rows.block[0].line_no)
    fixed,repairs=repair_supported_rules(compiled,checked,{'state':['[UNIT_A] TempChk => Disabled!']},
                                        None,{'state':[location]})
    assert repairs and fixed.log_types[0].rules[0].event_type.value=='info'
    fixed,_=compile_templates(fixed,rows)
    assert check_sample(rows,fixed)['complete']


def test_subfunction_start_and_end_preserve_the_same_complete_name():
    from analysis.pairing import pair_runs
    rows=sample(['subfunction4 Start.','subfunction4 End.'],kind='submodule')
    start=dict(id='start',regex=r'^subfunction(?P<subfunction>\d+) Start\.$',
               template='',event_type='subfunction_start')
    end=dict(id='end',regex=r'^(?P<subfunction>\S+) End\.$',
             template='',event_type='subfunction_end')
    profile=candidate([start,end],header=HEADER,kind='submodule')
    compiled,template_issues=compile_templates(profile,rows)
    checked=check_sample(rows,compiled)
    assert 'wrong_capture:subfunction' in checked['issues'][0]['problems']
    assert not template_issues
    locations={r.id:[dict(source_file=rows.block[0].source_file,line_no=n)]
               for r,n in zip(compiled.log_types[0].rules,(1,2))}
    fixed,repairs=repair_supported_rules(compiled,checked,
        {'start':['subfunction4 Start.'],'end':['subfunction4 End.']},None,locations)
    fixed,template_issues=compile_templates(fixed,rows)
    assert not template_issues and len(repairs)==1
    assert check_sample(rows,fixed)['complete']
    events=parse_sample_lines([(r.line_no,r.text) for r in rows.block],source_file=rows.block[0].source_file,
                              log_profile=fixed.log_types[0],profile_version=fixed.version_id)
    assert [e.attrs['subfunction'] for e in events]==['subfunction4','subfunction4']
    assert [p.status for p in pair_runs(events,complete=True)]==['paired']


def test_process_result_repair_does_not_retype_mixed_process_locations():
    rows=sample(['Retry SUCCESS.'],kind='submodule')
    rule=dict(id='retry',regex=r'^Retry (?P<status>SUCCESS)\.$',template='',event_type='process_result')
    profile=candidate([rule],header=HEADER,kind='submodule')
    profile.log_types[0].process_file_patterns=[r'^proc\.log$']
    checked=check_sample(rows,profile)
    locations=[dict(source_file=rows.block[0].source_file,line_no=1),
               dict(source_file='20261006/proc.log',line_no=2)]
    fixed,repairs=repair_supported_rules(profile,checked,
        {'retry':['Retry SUCCESS.','Retry SUCCESS.']},None,{'retry':locations})
    assert fixed==profile and not repairs


def test_punctuation_record_keeps_its_actual_text_without_an_invented_module():
    rule=dict(id='punctuation',regex=r'^(?P<submodule>\w+) -+$',template='',event_type='process_note')
    rows=sample(['---','---'])
    profile,checked,issues,repairs=run(rows,rule,{'punctuation':['---','---']})
    assert repairs and checked['complete'] and not issues
    assert profile.log_types[0].rules[0].regex=='^'+__import__('re').escape('---')+'$'
    assert checked['examples'][0]['captured']['submodule'] is None


def test_masked_identifiers_and_process_arguments_are_not_runtime_constants_or_sensor_units():
    from parsing.models import ProcessType
    rows=sample(['[PROC_A] ===> Run PROCESS [(@RMS@)]MASK123_PJ2@/recipe.rcp MASK123.A03 MASK123 15 mode.'])
    rule=dict(id='proc',regex=r'^\[(?P<submodule>\w+)\] ===> Run PROCESS \[\(@RMS@\)\](?P<recipe>\S+) '
              r'(?P<param_name>MASK123\.[A-Z0-9]+) MASK123 (?P<param_value>\d+) (?P<param_unit>mode)\.$',
              template='',event_type='process_run',param_name='MASK123')
    profile=candidate([rule],header=HEADER)
    profile.log_types[0].process_file_patterns=[r'^sequence\.log$']
    profile.log_types[0].process_type_map={'PROC_A':ProcessType.PROC}
    fixed,repairs=prepare_source_rules(profile,rows)
    assert repairs
    assert 'MASK123' not in fixed.log_types[0].rules[0].regex
    fixed,issues=compile_templates(fixed,rows)
    assert not issues and check_sample(rows,fixed)['complete']
    original=sample([rows.block[0].text.split('] ',1)[1].replace('MASK123','ACTUAL789')])
    assert check_sample(original,fixed)['complete']
    events=parse_sample_lines([(r.line_no,r.text) for r in original.block],source_file=original.block[0].source_file,
                              log_profile=fixed.log_types[0],profile_version=fixed.version_id)
    assert not events[0].params
    assert events[0].attrs['metadata_param_name']=='ACTUAL789.A03'
    assert events[0].attrs['metadata_param_value']=='15'
    assert prepare_source_rules(fixed,rows)[1]==[]


def test_private_literal_repair_does_not_rewrite_regex_declarations_or_character_classes():
    rows=sample(['[(@RMS@)]MASK123_PJ2@/recipe.rcp'])
    rule=dict(id='syntax',regex=r'^(?P<MASK123>[MASK123]+)$',template='',event_type='info')
    profile=candidate([rule],header=HEADER)
    repaired,repairs=prepare_source_rules(profile,rows)
    assert not repairs and repaired==profile


def test_function_argument_variants_have_one_complete_frame():
    rows=sample(['[UNIT_A] Run JOB44 first mode.','[UNIT_A] Run JOB44 first second mode.',
                 '[UNIT_A] Run JOB44 mode.'])
    rule=dict(id='args',regex=r'^\[(?P<submodule>\w+)\] Run (?P<function>\w+)(?: first(?: (?P<args>.+))?)? mode\.$',
              template='',event_type='function_run')
    profile,checked,issues,repairs=run(rows,rule)
    assert repairs and checked['complete'] and not issues
    events=parse_sample_lines([(r.line_no,r.text) for r in rows.block],source_file=rows.block[0].source_file,
                              log_profile=profile.log_types[0],profile_version=profile.version_id)
    assert [event.args for event in events]==[['first'],['first','second'],[]]


def test_unobserved_string_assignment_rule_is_repaired_from_its_actual_group_only():
    rows=sample(['configuration : MODE_A'])
    rule=dict(id='note',regex=r'^START SOMETHING$',template='',event_type='process_run')
    profile,checked,issues,repairs=run(rows,rule,{'note':['configuration : MODE_A']})
    assert repairs and checked['complete'] and not issues
    assert profile.log_types[0].rules[0].event_type.value=='info'


def test_process_variable_numbers_are_preserved_as_metadata_without_a_sensor_name():
    from parsing.models import ProcessType
    rows=sample(['[PROC_A] Run PROCESS recipe.rcp 15 mode.','[PROC_A] Run PROCESS recipe.rcp 24 mode.'])
    rule=dict(id='proc',regex=r'^\[(?P<submodule>\w+)\] Run PROCESS (?P<recipe>\S+) \d+ mode\.$',
              template='',event_type='process_run')
    profile=candidate([rule],header=HEADER)
    profile.log_types[0].process_type_map={'PROC_A':ProcessType.PROC}
    profile.log_types[0].process_file_patterns=[r'^sequence\.log$']
    prepared,repairs=prepare_source_rules(profile,rows)
    compiled,issues=compile_templates(prepared,rows)
    assert repairs and not issues and check_sample(rows,compiled)['complete']
    assert 'unbound_number_' in compiled.log_types[0].rules[0].regex


def test_unnamed_parameter_in_process_is_metadata_and_other_roles_stay_strict():
    raw=dict(id='proc',regex=r'^(?P<metadata_param_name>\w+) (?P<param_value>\d+)$',event_type='process_run')
    fixed=preserve_unbound_parameters(raw)
    assert '(?P<unbound_param_value>' in fixed['regex']
    assert preserve_unbound_parameters({**raw,'event_type':'param'})=={**raw,'event_type':'param'}


def test_uncaptured_private_token_does_not_leak_into_saved_template():
    from parsing.models import ProcessType
    rows=sample(['[PROC_A] Run PROCESS [(@RMS@)]MASK123_PJ2@/recipe.rcp MASK123.A03 MASK123 15 mode.'])
    rule=dict(id='proc',regex=r'^\[(?P<submodule>\w+)\] Run PROCESS \[\(@RMS@\)\](?P<recipe>\S+) '
              r'(?P<param_name>\S+) \S+ (?P<index>\d+) mode\.$',template='',event_type='process_run')
    profile=candidate([rule],header=HEADER)
    profile.log_types[0].process_type_map={'PROC_A':ProcessType.PROC}
    profile.log_types[0].process_file_patterns=[r'^sequence\.log$']
    profile,_=prepare_source_rules(profile,rows)
    profile,issues=compile_templates(profile,rows)
    assert not issues
    assert 'MASK123' not in profile.log_types[0].rules[0].template
    original=sample([rows.block[0].text.split('] ',1)[1].replace('MASK123','ACTUAL789')])
    assert check_sample(original,profile)['complete']
    events=parse_sample_lines([(r.line_no,r.text) for r in original.block],source_file=original.block[0].source_file,
                              log_profile=profile.log_types[0],profile_version=profile.version_id)
    assert events[0].attrs['metadata_param_name']=='ACTUAL789.A03'


def test_process_anonymous_tokens_preserve_entire_variable_arguments_and_suffixes():
    import re
    from parsing.models import ProcessType
    messages=['[PROC_A] Run PROCESS recipe.rcp LOT77.A03 LOT77 18 mode.',
              '[PROC_A] Run PROCESS recipe.rcp LOT88.B02 LOT88 1 mode.']
    value=sample(messages)
    rule=dict(id='proc',regex=r'^\[(?P<submodule>\w+)\] Run PROCESS (?P<recipe>\S+) '
              r'[^\s]+ \S+ (?P<slot>\d+) mode\.$',template='',event_type='process_run')
    original=candidate([rule],header=HEADER)
    original.log_types[0].process_type_map={'PROC_A':ProcessType.PROC}
    original.log_types[0].process_file_patterns=[r'^sequence\.log$']
    assert compile_templates(original,value)[1]  # Variable suffixes formerly stayed literal.
    prepared,repairs=prepare_source_rules(original,value)
    compiled,issues=compile_templates(prepared,value)
    assert repairs and not issues and check_sample(value,compiled)['complete']
    changed='[PROC_A] Run PROCESS different.rcp OTHER.C99 OTHER -5 mode.'
    # Adding captures never broadens the generated grammar (slot stays unsigned).
    assert re.match(original.log_types[0].rules[0].regex,changed) is None
    assert re.match(compiled.log_types[0].rules[0].regex,changed) is None
    changed=changed.replace('-5','25')
    found=re.fullmatch(compiled.log_types[0].rules[0].regex,changed)
    assert found['recipe']=='different.rcp' and found['slot']=='25'
    assert {value for key,value in found.groupdict().items() if key.startswith('opaque_arg_')}=={'OTHER.C99','OTHER'}
    assert prepare_source_rules(compiled,value)[1]==[]


def test_opaque_argument_preparation_leaves_assertions_and_backreferences_unchanged():
    from parsing.proposal_rule_repairs import preserve_opaque_arguments
    for pattern in (r'^(?P<ref>\S+) \1$',r'^(?!STOP)\S+$',r'^(?P<ref>\S+)(?P=ref)$'):
        assert preserve_opaque_arguments(pattern)==pattern


def test_source_warning_cannot_become_an_error_even_when_regex_matches():
    rule=dict(id='warning',regex=r'^WARNING : (?P<warning>.+)$',template='',event_type='error',level='WARN')
    profile,checked,issues,repairs=run(sample(['WARNING : Response delayed']),rule)
    assert repairs and checked['complete'] and not issues
    assert profile.log_types[0].rules[0].event_type.value=='info'
    assert profile.log_types[0].rules[0].level.value=='WARN'


def test_mentor_process_arguments_gain_verified_slot_but_unknown_layout_stays_opaque():
    from parsing.models import ProcessType
    lines = sample(['[FUNC_FNC_PROC] ===> Run PROCESS [(@RMS@)]DUMMYLOT003_PJ2@202610071000/TEST_RCP_03.rcp DUMMYLOT003.C01 DUMMYLOT003 12 mode.'],kind='submodule')
    rule = dict(id='run',regex=r'^\[(?P<submodule>FUNC_FNC_PROC)\] ===> Run PROCESS \[\(@RMS@\)\]'
                r'(?P<recipe>\S+\.rcp) (?P<args>.*?) mode\.$',template='',event_type='process_run')
    value = candidate([rule],header=HEADER,kind='submodule')
    value.log_types[0].process_type_map={'FUNC_FNC_PROC':ProcessType.PROC}
    fixed,repairs=prepare_source_rules(value,lines)
    assert repairs
    match=__import__('re').match(fixed.log_types[0].rules[0].regex,
        lines.block[0].text.split('] ',1)[1])
    assert match and match['slot']=='12' and match['wafer']=='DUMMYLOT003.C01'
    other=sample(['[FUNC_FNC_PROC] ===> Run PROCESS [(@RMS@)]DUMMYLOT003_PJ2@202610071000/TEST_RCP_03.rcp DUMMYLOT003.C01 DUMMYLOT003 mode.'],kind='submodule')
    unchanged,_=prepare_source_rules(value,other)
    assert 'slot' not in __import__('re').compile(unchanged.log_types[0].rules[0].regex).groupindex
