"""Whole-period gate catches process identity lost by an otherwise matching rule."""
import json
from pathlib import Path

from parsing.full_trial import trial_parse
from parsing.models import LogFile
from parsing.profile import ParsingProfile
from parsing.runner import FileJob


def test_process_slot_missing_is_visible_and_blocks_ai_approval(tmp_path):
    profile=ParsingProfile.model_validate(json.loads((Path(__file__).parents[1]/'parsing/profiles/dummy_etch.json').read_text(encoding='utf-8')))
    folder=tmp_path/'20261006';folder.mkdir()
    path=folder/'FUNC_FNC_PROC_18.log'
    path.write_text('[2026/10/06 18:22:41.159][Module1] (  763-I-Func_code.cpp      ) '
        '[FUNC_FNC_PROC] ===> Run PROCESS  [(@RMS@)]DUMMYLOT003_PJ2@261006182241/'
        'Module1/RUN/Process/Module1/Process/TEST/TEST_RCP_03.rcp '
        'DUMMYLOT003.A03 DUMMYLOT003 15 mode.\n',encoding='utf-8')
    file=LogFile(source_root='Module1',source_file='20261006/FUNC_FNC_PROC_18.log',
        date='20261006',hour=18,log_type='submodule',is_process_file=True,
        size=path.stat().st_size,mtime=path.stat().st_mtime)
    job=FileJob(path,file,pm='Module1')
    good=trial_parse([job],profile,workers=1)
    assert good.can_approve and good.missing_metadata=={}
    kind=profile.log_types[1]
    rules=[]
    for rule in kind.rules:
        if rule.id=='process_run':
            rule=type(rule).model_validate({**rule.model_dump(mode='json'),
                'regex':rule.regex.replace('(?P<slot>','(?P<opaque_slot>')})
        rules.append(rule)
    changed=profile.model_copy(update={'log_types':[profile.log_types[0],kind.model_copy(update={'rules':rules}),profile.log_types[2]]})
    trial=trial_parse([job],changed,workers=1)
    assert trial.unparsed_lines==0 and trial.missing_metadata['slot']==1
    assert not trial.can_approve and trial.examples['slot']==['Module1/20261006/FUNC_FNC_PROC_18.log:1']


def test_whole_period_counts_are_kept_per_log_type_and_old_checks_still_load(tmp_path):
    # -579: the screen names which log type the unread lines are in, not only the day's total
    from parsing.full_trial import FullTrial
    kinds = ('sequence', 'submodule')
    profile = ParsingProfile.model_validate({'name': 'kinds', 'version': 1, 'status': 'draft', 'source': 'manual', 'log_types': [
        {'log_type': kind, 'file_patterns': ['^' + kind + r'\.log$'],
         'header': {'regex': r'^\[(?P<ts>[^\]]+)\]\s*', 'ts_format': '%Y-%m-%d %H:%M:%S'},
         'rules': [{'id': 'ok', 'regex': r'^OK (?P<value>\w+)$', 'template': 'OK <*>', 'event_type': 'info'}]} for kind in kinds]})
    texts = {'sequence': '[2026-10-06 18:00:00] OK V1\nnot a log line\n', 'submodule': '[2026-10-06 18:00:01] OK V2\n'}
    jobs = []
    for kind in kinds:
        path = tmp_path / (kind + '.log')
        path.write_text(texts[kind], encoding='utf-8')
        jobs.append(FileJob(path, LogFile(source_root='Module1', source_file='20261006/' + path.name, date='20261006',
                                          log_type=kind, size=path.stat().st_size, mtime=path.stat().st_mtime), pm='Module1'))
    trial = trial_parse(jobs, profile, workers=1)
    assert trial.unparsed_lines == 1 and trial.lines == 3
    assert {kind: value.model_dump() for kind, value in trial.kind_lines.items()} == {
        'sequence': {'lines': 2, 'unparsed': 1, 'partial': 0}, 'submodule': {'lines': 1, 'unparsed': 0, 'partial': 0}}
    saved = trial.model_dump(mode='json')
    del saved['kind_lines']  # a check saved before -579
    assert FullTrial.model_validate(saved).kind_lines == {}
