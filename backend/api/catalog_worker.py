"""Isolated, metadata-only filesystem work. Never opens log content or a DB."""
import json
from pathlib import Path
import re
import stat
import sys
from datetime import datetime, timedelta

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from parsing import catalog
from parsing.profile import ParsingProfile
from parsing import debug_log

MAX_BYTES = 8 * 1024 * 1024


def identity(path, value=None):
    value = value or path.stat()
    # -549: 폴더 크기는 SMB가 같은 폴더에도 0과 색인 할당 크기(1,048,576 등)를 번갈아 준다. 폴더 변화는 수정 시각이 잡는다
    size = 0 if stat.S_ISDIR(value.st_mode) else value.st_size
    # strict: 미리 받은 stat을 쓸 때도 그 뒤 지워진 경로는 FileNotFoundError(다시 조회)다
    return [str(path.resolve(strict=True)), value.st_dev, value.st_ino, size, value.st_mtime_ns]


def contained(path, base):
    if not path.resolve().is_relative_to(base.resolve()):
        raise PermissionError('Path escapes registered root.')


def dispatch(data):
    operation = data['operation']
    if operation == 'infer':
        selected = data['selected_path']
        path = Path(selected)
        if not (stat.S_ISDIR(path.stat().st_mode) or stat.S_ISREG(path.stat().st_mode)):
            raise ValueError('Unsupported selected path.')
        candidates = [selected[:m.start()] + '{날짜}' + selected[m.end():]
                      for m in re.finditer(re.escape(data['target_date']), selected)]
        if len(candidates) > 20:
            raise ValueError('Too many candidates.')
        return {'state': 'not_found' if not candidates else 'matched' if len(candidates) == 1 else 'ambiguous', 'candidates': candidates}
    template = data['template']
    base = catalog.root_dir(template)
    if not stat.S_ISDIR(base.stat().st_mode):
        raise FileNotFoundError('Missing root.')
    before = identity(base)
    if operation == 'check':
        # Consume the iterator so even a partial enumeration failure is visible.
        for _ in base.iterdir():
            pass
        if before != identity(base):
            return {'changed': True}
        return {}
    if operation == 'dates':
        dated = catalog.dated_paths(template, data['month'])
        dates, identities = [date for date, _ in dated], []
        base_real = base.resolve()  # -549: 날짜마다 다시 구하지 않는다(공유 경로 왕복)
        for date, info in dated:
            path = catalog.os_path(template.replace('{날짜}', date))  # -475: base(root_dir)와 같은 확장 경로 꼴
            try:
                value = identity(path, info)  # -549: dated_paths가 이미 stat했다
            except FileNotFoundError:  # 목록을 만든 뒤 지워졌다. 기준 경로 없음이 아니라 다시 조회다
                return {'changed': True}
            if not Path(value[0]).is_relative_to(base_real):  # contained와 같은 검사, identity가 이미 구한 실제 경로로
                raise PermissionError('Path escapes registered root.')
            identities.append(value)
        result = {'items': dates, 'identity': identities}
    elif operation in ('files', 'range'):
        profile = None if data['profile'] is None else ParsingProfile.model_validate(data['profile'])
        if operation == 'files':
            dates = [data['target_date']]
        else:
            first, last = datetime.fromisoformat(data['start']), datetime.fromisoformat(data['end'])
            if (last < first or first.tzinfo is not None or last.tzinfo is not None or
                    (last.date() - first.date()).days > 1):
                raise ValueError('Invalid local observation range.')
            dates = []
            current = first.date()
            while current <= last.date():
                dates.append(current.strftime('%Y%m%d'))
                if current == last.date():
                    break
                current += timedelta(days=1)
        def days_identity():
            values = []
            for date in dates:
                day = catalog.os_path(template.replace('{날짜}', date))
                contained(day, base)
                try:
                    values.append(identity(day))
                except FileNotFoundError:
                    values.append(None)
            return values
        day_before = days_identity()
        files = (catalog.list_files(template, data['target_date'], profile, data['pm']) if operation == 'files' else
                 catalog.files_in_range(template, data['start'], data['end'], profile, data['pm']))
        # -510: 파일마다 다시 stat·resolve하지 않는다. 공유 경로에서는 그 왕복이 파일 수만큼 늘어 경로 조회 제한을 넘었다.
        # 파일 크기·시각은 목록이 폴더를 한 번 읽어 얻어 items에 있고, 기준 폴더 밖 링크는 목록이 거부한다.
        # 목록 중 추가·삭제는 날짜 폴더 비교가, 분석 직전 변화는 파일 파이프라인 재확인이 잡는다.
        day_after = days_identity()
        if day_before != day_after:
            return {'changed': True}
        result = {'items': [file.model_dump(mode='json') for file in files], 'identity': day_after}
    else:
        raise ValueError('Unknown operation.')
    if before != identity(base):
        return {'changed': True}
    return result


def main():
    try:
        data = json.loads(sys.stdin.buffer.read(MAX_BYTES + 1))
        result = {'data': dispatch(data)}
        output = json.dumps(result, ensure_ascii=True, allow_nan=False).encode('ascii')
        if len(output) > MAX_BYTES:
            output = b'{"error":"budget"}'
    except PermissionError:
        output = b'{"error":"denied"}'
    except (FileNotFoundError, NotADirectoryError):
        output = b'{"error":"missing"}'
    except (ValueError, TypeError, KeyError):
        output = b'{"error":"invalid"}'
    except OSError:
        output = b'{"error":"unavailable"}'
    except Exception:
        debug_log.exception('catalog_worker')
        output = b'{"error":"internal"}'
    sys.stdout.buffer.write(output)


if __name__ == '__main__':
    main()
