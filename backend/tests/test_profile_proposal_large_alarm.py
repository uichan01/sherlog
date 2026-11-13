"""Exact byte boundaries through real sampling/validation workers and the HTTP API."""
import json
import time

import pytest

from api.catalog_worker import identity
from api.proposal_limits import ALARM_FILE_BYTES, FILE_BYTES, TOTAL_BYTES
from api.proposal_sample_worker import BoundedFile, BudgetExceeded
from api.settings_models import RootConfig
from test_profile_proposals import prepared, body, post, count
from test_profiles_api import running


def write_log(path, size, row_size=4096):
    # Valid synthetic rows, well below the existing 128 KiB/100,000-line bounds.
    prefix = b'[2026-10-06 18:00:00] OK '
    full, remainder = divmod(size, row_size)
    row = prefix + b'V' * (row_size - len(prefix) - 1) + b'\n'
    with path.open('wb') as stream:
        for _ in range(full):
            stream.write(row)
        if remainder:
            assert remainder > len(prefix) + 1
            stream.write(prefix + b'V' * (remainder - len(prefix) - 1) + b'\n')
    assert path.stat().st_size == size
    return full + bool(remainder)


@pytest.mark.parametrize('total_maximum', [False, True], ids=['alarm-16MiB', 'total-32MiB'])
@pytest.mark.parametrize('row_size', [4096, 256], ids=['long-rows', 'many-rows'])
def test_maximum_alarm_completes_sample_generation_validation_and_storage(prepared, tmp_path, total_maximum, row_size):
    client, runtime, day, provider = prepared
    alarm_root = tmp_path / 'registered-alarm'
    alarm_day = alarm_root / '20261006'
    alarm_day.mkdir(parents=True)
    (day / 'alarm.log').unlink()
    settings, tag = runtime.settings.get()
    settings.alarm_roots['EQ1'] = RootConfig(
        path_template=str(alarm_root / '{날짜}'), source_type='SYNTHETIC', masking_scope='synthetic')
    runtime.settings.replace(settings, tag)
    value = body()
    value['samples']['files'][-1]['source_root'] = 'alarm'
    alarm_lines = write_log(alarm_day / 'alarm.log', ALARM_FILE_BYTES, row_size)
    if total_maximum:
        write_log(day / 'sequence.log', FILE_BYTES, row_size)
        write_log(day / 'submodule.log', FILE_BYTES, row_size)
        alarm_lines += write_log(alarm_day / 'alarm_extra.log', TOTAL_BYTES - ALARM_FILE_BYTES - 2 * FILE_BYTES, row_size)
        value['samples']['files'].append(dict(source_root='alarm', source_file='20261006/alarm_extra.log', log_type='alarm'))
        assert sum(path.stat().st_size for folder in (day, alarm_day) for path in folder.glob('*.log')) == TOTAL_BYTES

        def include_extra_alarm(candidate):
            for kind in candidate['log_types']:
                if kind['log_type'] == 'alarm':
                    kind['file_patterns'] = [r'^alarm(?:_extra)?\.log$']
        provider.mutate = include_extra_alarm
    started = time.monotonic()
    response = post(client, value)
    elapsed = time.monotonic() - started
    assert response.status_code == 201, response.text
    assert count(runtime) == 1
    assert len(provider.requests) == 3
    sample = next(request.sample for request in provider.requests if request.sample.log_type == 'alarm')
    assert sample.total_lines == alarm_lines
    assert sample.used_tokens <= sample.max_tokens == 18_000
    saved = json.loads(runtime.profiles.repository.get('candidate-v1')['generation_json'])
    assert saved['full_trial']['can_approve'] is True
    assert saved['full_trial']['unparsed_lines'] == saved['full_trial']['partial_lines'] == 0
    assert not saved['full_trial']['failed_files']
    print(f'maximum={"total-32MiB" if total_maximum else "alarm-16MiB"}; elapsed={elapsed:.2f}s; '
          f'row_bytes={row_size}; alarm_lines={sample.total_lines}; sample_tokens={sample.used_tokens}/{sample.max_tokens}; stored=1')


@pytest.mark.parametrize('overflow', ['alarm', 'total'])
def test_one_byte_over_limit_is_rejected_before_provider(prepared, overflow):
    client, runtime, day, provider = prepared
    value = body()
    sizes = {'alarm.log': ALARM_FILE_BYTES + 1}
    if overflow == 'total':
        sizes = {'sequence.log': FILE_BYTES, 'submodule.log': FILE_BYTES,
                 'alarm.log': ALARM_FILE_BYTES, 'alarm_extra.log': 8 * 1024 * 1024 + 1}
        value['samples']['files'].append(dict(source_root='Module1', source_file='20261006/alarm_extra.log', log_type='alarm'))
    for name, size in sizes.items():
        with (day / name).open('wb') as stream:
            stream.truncate(size)
    response = post(client, value)
    assert response.status_code == 503, response.text
    assert response.json()['error']['details'] == [dict(field='samples.files', reason='sample_read_budget')]
    assert '16 MiB' in response.json()['error']['message'] and '32 MiB' in response.json()['error']['message']
    assert not provider.requests and count(runtime) == 0


@pytest.mark.parametrize('kind,size,budget', [
    ('alarm', ALARM_FILE_BYTES + 1, TOTAL_BYTES),
    ('submodule', FILE_BYTES + 1, TOTAL_BYTES),
    ('alarm', 1024, 1023),
])
def test_sampler_independently_enforces_kind_and_remaining_budget(tmp_path, kind, size, budget):
    path = tmp_path / 'sample.log'
    with path.open('wb') as stream:
        stream.truncate(size)
    info = path.stat()
    file = dict(path=str(path), base=str(tmp_path), log_type=kind,
                identity=identity(path) + [info.st_mode, info.st_ctime_ns])
    with pytest.raises(BudgetExceeded):
        BoundedFile(file, [budget]).read_bytes()
