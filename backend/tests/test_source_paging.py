"""Bidirectional physical source pages over isolated synthetic job snapshots."""
import os
import pytest
from test_events_api import running, seed, request, valid, error


@pytest.mark.parametrize('encoding,newline,bom', [('utf-8','\n',''),('utf-8','\r\n','\ufeff'),('cp949','\r\n','')])
def test_source_pages_cover_snapshot_both_directions(running, encoding, newline, bom):
    client, runtime, day = running
    text = [f'한글 기록 {number}' for number in range(1, 101)]
    raw = (bom + newline.join(text)).encode(encoding)
    path, events = seed(runtime, day, raw, encodings=[encoding])
    target = events[49]
    initial = valid(request(client, target), 'SourceExcerpt')
    assert [line['line_no'] for line in initial['lines']] == list(range(35,66))
    # Appended physical lines must never become part of a historical source page.
    with path.open('ab') as stream:
        stream.write((newline + 'new after analysis').encode(encoding))
    for direction in ('before','after'):
        page = initial
        seen = []
        while page[direction + '_cursor']:
            page = valid(request(client, target, cursor=page[direction + '_cursor']), 'SourceExcerpt')
            assert 1 <= len(page['lines']) <= 15
            assert page['state'] == 'appended'
            assert all(not line['is_target'] for line in page['lines'])
            assert all(line['text'] == text[line['line_no']-1] for line in page['lines'])
            seen = page['lines'] + seen if direction=='before' else seen + page['lines']
        assert [line['line_no'] for line in seen] == list(range(1,35) if direction=='before' else range(66,101))


def test_cursor_binding_validation_and_expiry(running):
    client, runtime, day = running
    _, events = seed(runtime, day, b'row\n' * 100)
    token = valid(request(client, events[49]), 'SourceExcerpt')['after_cursor']
    error(request(client, events[49], cursor=token+'x'),400,'INVALID_CURSOR')
    error(request(client, events[50], cursor=token),409,'CURSOR_STALE')
    _, other = seed(runtime, day, b'other\n' * 100, job='j2', name='other.log')
    error(request(client, other[49], job='j2', cursor=token),409,'CURSOR_STALE')
    assert request(client, events[49], cursor=token, before=15).status_code==422
    assert request(client, events[49], cursor='').status_code==422
    runtime.events.cursors.ttl=-1
    error(request(client, events[49], cursor=token),409,'CURSOR_STALE')


def test_pages_recheck_source_file_and_mtime(running):
    client, runtime, day = running
    path, events = seed(runtime, day, b'row\n' * 100)
    token = valid(request(client, events[49]), 'SourceExcerpt')['before_cursor']
    stat=path.stat()
    path.write_bytes(b'bad\n' * 100)
    os.utime(path,(stat.st_atime,stat.st_mtime+2))
    error(request(client, events[49], cursor=token),409,'SOURCE_CHANGED')
