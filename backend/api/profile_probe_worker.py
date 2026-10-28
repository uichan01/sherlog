"""Check sample readability/identity without reading its content."""
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(1, str(Path(__file__).resolve().parent))  # embeddable Python(._pth)은 스크립트 폴더를 자동으로 넣지 않는다
from catalog_worker import contained, identity


def probe(files):
    results = []
    for file in files:
        path, base = Path(file['path']), Path(file['base'])
        contained(path, base)
        info = path.stat()
        before = identity(path) + [info.st_mode, info.st_ctime_ns]
        readable = False
        try:
            with path.open('rb') as stream:
                opened = os.fstat(stream.fileno())
                if (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns) != (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns):
                    return {'changed': True}
                readable = True
        except PermissionError:
            pass
        after = path.stat()
        if before != identity(path) + [after.st_mode, after.st_ctime_ns]:
            return {'changed': True}
        results.append({'identity': before, 'readable': readable})
    return {'samples': results}


def main():
    try:
        data = json.loads(sys.stdin.buffer.read(8 * 1024 * 1024 + 1))
        output = {'data': probe(data['files'])}
    except PermissionError:
        output = {'error': 'denied'}
    except (FileNotFoundError, NotADirectoryError):
        output = {'error': 'missing'}
    except Exception:
        output = {'error': 'unavailable'}
    sys.stdout.buffer.write(json.dumps(output, ensure_ascii=True).encode('ascii'))


if __name__ == '__main__':
    main()
