"""Owned, cancellable source I/O process; never opens a database."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(1, str(Path(__file__).resolve().parent))  # embeddable Python(._pth)은 스크립트 폴더를 자동으로 넣지 않는다
from source_reader import read_source, SourceChanged, SourceLineTooLarge


def main():
    try:
        data = json.loads(sys.stdin.buffer.read(64 * 1024 + 1))
        result = {'data': read_source(data)}
    except PermissionError:
        result = {'error': 'denied'}
    except (FileNotFoundError, NotADirectoryError):
        result = {'error': 'missing'}
    except SourceChanged:
        result = {'error': 'changed'}
    except SourceLineTooLarge:
        result = {'error': 'line_large'}
    except OSError:
        result = {'error': 'unavailable'}
    except Exception:
        result = {'error': 'invalid'}
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=True, allow_nan=False).encode('ascii'))


if __name__ == '__main__':
    main()
