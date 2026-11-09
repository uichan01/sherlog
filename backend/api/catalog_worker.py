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

MAX_BYTES = 8 * 1024 * 1024


def identity(path):
    value = path.stat()
    return [str(path.resolve()), value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns]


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
        dates = catalog.list_dates(template)
        dates = [date for date in dates if date.startswith(data['month'])]
        identities = []
        for date in dates:
            path = catalog.os_path(template.replace('{날짜}', date))  # -475: base(root_dir)와 같은 확장 경로 꼴
            contained(path, base)
            try:
                identities.append(identity(path))
            except FileNotFoundError:  # 목록을 만든 뒤 지워졌다. 기준 경로 없음이 아니라 다시 조회다
                return {'changed': True}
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
        identities = []
        for file in files:
            path = base / file.source_file
            contained(path, base)
            try:
                info = path.stat()
                if info.st_size != file.size or info.st_mtime != file.mtime:
                    return {'changed': True}
                identities.append(identity(path))
            except FileNotFoundError:  # 목록을 만든 뒤 지워졌다. 기준 경로 없음이 아니라 다시 조회다
                return {'changed': True}
        day_after = days_identity()
        if day_before != day_after:
            return {'changed': True}
        result = {'items': [file.model_dump(mode='json') for file in files], 'identity': identities}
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
        output = b'{"error":"internal"}'
    sys.stdout.buffer.write(output)


if __name__ == '__main__':
    main()
