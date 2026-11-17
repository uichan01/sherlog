"""Bounded DATA sampling in a disposable process; no network, DB or logging."""
import json
from pathlib import Path
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api.catalog_worker import contained, identity
from api.proposal_limits import TOTAL_BYTES, file_byte_limit
from parsing.sampling import select_sample
from parsing import debug_log

LINE_BYTES = 128 * 1024
MAX_LINES = 100_000
WIRE_BYTES = 8 * 1024 * 1024


class BudgetExceeded(Exception):
    pass


class SourceChanged(Exception):
    pass


class BoundedFile:
    def __init__(self, file, budget):
        self.file = file
        self.budget = budget

    def read_bytes(self):
        file = self.file
        path, base = Path(file['path']), Path(file['base'])
        contained(path, base)
        before = path.stat()
        proof = identity(path) + [before.st_mode, before.st_ctime_ns]
        if proof != file['identity'] or not stat.S_ISREG(before.st_mode):
            raise SourceChanged()
        limit = min(file_byte_limit(file['log_type']), self.budget[0])
        if before.st_size > limit:
            raise BudgetExceeded()
        with path.open('rb') as stream:
            import os
            opened = os.fstat(stream.fileno())
            if (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns) != (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns):
                raise SourceChanged()
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise BudgetExceeded()
        self.budget[0] -= len(raw)
        lines = raw.split(b'\n')
        if len(lines) > MAX_LINES or any(len(line) > LINE_BYTES for line in lines):
            raise BudgetExceeded()
        contained(path, base)
        after = path.stat()
        if identity(path) + [after.st_mode, after.st_ctime_ns] != proof:
            raise SourceChanged()
        return raw


def sample(data):
    budget = [TOTAL_BYTES]
    output = []
    for kind in ('sequence', 'submodule', 'alarm'):
        files = [(file['source_file'], BoundedFile(file, budget)) for file in data['files'] if file['log_type'] == kind]
        if not files and kind == 'alarm':
            continue  # -572: optional kind
        chosen = select_sample(files, kind, seed=0)
        if not chosen.block and not chosen.lines:
            return {'error': 'empty', 'kind': kind}  # -609: every selected file of this kind is empty
        output.append(chosen.model_dump(mode='json'))
    return {'data': {'samples': output}}


def main():
    try:
        raw = sys.stdin.buffer.read(WIRE_BYTES + 1)
        result = sample(json.loads(raw)) if len(raw) <= WIRE_BYTES else {'error':'budget'}
    except BudgetExceeded:
        result = {'error':'budget'}
    except SourceChanged:
        result = {'data':{'changed':True}}
    except PermissionError:
        result = {'error':'denied'}
    except (FileNotFoundError, NotADirectoryError):
        result = {'error':'missing'}
    except Exception:
        debug_log.exception('proposal_sample_worker')
        result = {'error':'invalid'}
    wire = json.dumps(result, ensure_ascii=True, allow_nan=False).encode('ascii')
    sys.stdout.buffer.write(wire if len(wire) <= WIRE_BYTES else b'{"error":"budget"}')


if __name__ == '__main__':
    main()
