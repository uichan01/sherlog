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
