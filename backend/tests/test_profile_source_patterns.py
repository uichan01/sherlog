"""Source-owned ERROR frames preserve prose without typo-specific corrections."""
import asyncio
import re

import pytest

from api.catalog_runner import CatalogRunner
from ai.toby.profile_provider import CHECK_WORKER
from parsing.proposal_source_patterns import source_error_pattern
from parsing.engine import parse_sample_lines
from parsing.profile import ParsingProfile
from test_profile_fields import candidate,rows,CONTEXT


def test_source_prose_and_metadata_positions_survive_different_identifiers():
    messages=['[DEVICE_A] ERROR : Optical response missing route_ref=R-A.2 command_ref=C7',
              '[DEVICE_B] ERROR : Optical response missing route_ref=R-B.3 command_ref=C8']
    observed=[dict(submodule=dict(value=name)) for name in ('DEVICE_A','DEVICE_B')]
    pattern=source_error_pattern(messages,observed)
    assert pattern and 'Optical' in pattern
    assert 'DEVICE_A' not in pattern and 'R-A' not in pattern and 'C7' not in pattern
    changed='[UNIT_OTHER] ERROR : Optical response missing route_ref=X-9.4 command_ref=Z10'
    assert re.fullmatch(pattern,changed).groupdict()==dict(submodule='UNIT_OTHER',route_ref='X-9.4',command_ref='Z10')
    assert not re.fullmatch(pattern,changed.replace('ERROR','INFO'))
    assert not re.fullmatch(pattern,changed.replace('Optical','Different'))


@pytest.mark.parametrize('messages,observed',[
    (['[DEVICE_A] ERROR : Failed'],[{}]),
    (['[INFO] ERROR : Failed'],[{}]),
    (['Note ERROR : Failed'],[{}]),
    (['ERROR : Failed ref="two words"'],[{}]),
    (['ERROR : First failure','ERROR : Different failure'],[{},{}]),
    (['ERROR : Failure','INFO : Failure'],[{},{}]),
])
def test_unsupported_or_unconfirmed_layouts_remain_unrepaired(messages,observed):
    assert source_error_pattern(messages,observed) is None


def test_error_numbers_and_reserved_or_repeated_metadata_keys_remain_attributes():
    messages=['ERROR : Wait exceeded 30000 ms status=FAILED ref=A-1 ref=B-2',
              'ERROR : Wait exceeded 40000 ms status=FAILED ref=A-2 ref=B-3']
    pattern=source_error_pattern(messages,[{},{}])
    found=re.fullmatch(pattern,'ERROR : Wait exceeded 50000 ms status=UNKNOWN ref=C-4 ref=D-5')
    assert found.groupdict()==dict(error_number_1='50000',metadata_status='UNKNOWN',ref='C-4',ref_2='D-5')


def test_worker_repairs_unobserved_rule_from_its_owner_source_and_revalidates_saved_regex():
    messages=['[DEVICE_A] ERROR : Optical response missing route_ref=R-A.2 command_ref=C7',
              '[DEVICE_A] ERROR : Optical response missing route_ref=R-B.3 command_ref=C8']
    sample=rows(*messages,kind='submodule')
    bad=dict(id='own:error',regex=r'^\[(?P<submodule>\w+)\] ERROR : Optcial response missing '
             r'route_ref=(?P<route_ref>\S+) command_ref=(?P<command_ref>\S+)$',
             template='',event_type='error',level='ERROR')
    profile=candidate([bad],kind='submodule')
    async def run():
        runner=CatalogRunner(timeout=10,max_workers=1)
        try:
            return await runner.run(dict(profile=profile.model_dump(mode='json'),sample=sample.model_dump(mode='json'),
                context=CONTEXT,resolve_order=True,rule_examples={'own:error':[
                    dict(source_file=row.source_file,line_no=row.line_no) for row in sample.block]}),worker=CHECK_WORKER)
        finally:
            await runner.close()
    checked=asyncio.run(run())
    assert checked['complete'],checked
    assert checked['review_required']['server_source_rule_repairs']==1
    repair=next(r for r in checked['server_rule_repairs'] if r.get('repair_kind')=='source_error_frame')
    assert repair['source_locations']==[dict(source_file=row.source_file,line_no=row.line_no) for row in sample.block]
    fixed=ParsingProfile.model_validate(checked['compiled_profile'])
    assert fixed.log_types[0].rules[0].event_type.value=='error'
    assert 'Optcial' not in fixed.log_types[0].rules[0].regex
    events=parse_sample_lines([(r.line_no,r.text) for r in sample.block],source_file=sample.block[0].source_file,
                              log_profile=fixed.log_types[0],profile_version=fixed.version_id,pm='CELL_7')
    assert [e.attrs['route_ref'] for e in events]==['R-A.2','R-B.3']
    assert all(e.submodule=='DEVICE_A' and e.level.value=='ERROR' for e in events)


def test_other_groups_do_not_supply_the_literals_for_an_unobserved_rule():
    pattern=source_error_pattern(['ERROR : Actual owner prose'],[{}])
    assert re.fullmatch(pattern,'ERROR : Actual owner prose')
    assert not re.fullmatch(pattern,'ERROR : Another group prose')
