"""Find Windows 8/10-only imports in PE files (.pyd/.dll/.exe) — a Windows 7 load-failure heuristic.

python scripts/win7_imports.py <folder>...   → prints every risky import, exit 1 if any.

Reads the import and delay-import tables only. API sets (api-ms-win-*, ext-ms-*) are an allowlist:
only the UCRT ones, the sets Windows 7 SP1 itself provides and the forwarders the Universal CRT
update installs pass. Plain system DLLs (kernel32 ...) are checked against a list of Windows 8+
functions, so a function missing from that list still gets through. Functions resolved at run time
with GetProcAddress (string hits, usually a guarded fallback) and ordinal imports are listed for review.
"""
from pathlib import Path
import struct
import sys

# Present on Windows 8 or later only. ProcessPrng is what Rust 1.78+ std links (Windows 10).
WIN8_PLUS = {'ProcessPrng', 'GetSystemTimePreciseAsFileTime', 'WaitOnAddress', 'WakeByAddressSingle',
             'WakeByAddressAll', 'CreateFile2', 'CopyFile2', 'PrefetchVirtualMemory', 'SetThreadDescription',
             'GetThreadDescription', 'GetCurrentPackageId', 'GetCurrentThreadStackLimits', 'SetThreadInformation',
             'GetOverlappedResultEx', 'VirtualAlloc2', 'MapViewOfFile3', 'SetProcessMitigationPolicy'}
# Windows 7 SP1 apisetschema (all l1-1-0) and the forwarders the Universal CRT update (KB2999226) adds.
WIN7_API_SETS = ({f'api-ms-win-core-{name}-l1-1-0.dll' for name in (
    'console datetime debug delayload errorhandling fibers file handle heap interlocked io libraryloader localization '
    'localregistry memory misc namedpipe processenvironment processthreads profile rtlsupport string synch sysinfo '
    'threadpool util xstate').split()}
    | {f'api-ms-win-{name}-l1-1-0.dll' for name in (
        'security-base security-lsalookup security-sddl service-core service-management service-winsvc').split()}
    | {'api-ms-win-core-file-l1-2-0.dll', 'api-ms-win-core-file-l2-1-0.dll', 'api-ms-win-core-localization-l1-2-0.dll',
       'api-ms-win-core-processthreads-l1-1-1.dll', 'api-ms-win-core-synch-l1-2-0.dll', 'api-ms-win-core-timezone-l1-1-0.dll'})


def unsupported_api_set(dll):
    return dll.startswith(('api-ms-win-', 'ext-ms-')) and not dll.startswith('api-ms-win-crt-') and dll not in WIN7_API_SETS


def imports(data, *, include_delayed=True):
    """{dll name (lower): {function names}} from the import and delay-import tables."""
    pe = struct.unpack_from('<I', data, 0x3C)[0]
    if data[pe:pe + 4] != b'PE\0\0':
        raise ValueError('not a PE file')
    sections, optional_size = struct.unpack_from('<H12xH', data, pe + 6)
    optional = pe + 24
    wide = struct.unpack_from('<H', data, optional)[0] == 0x20B
    directories = optional + (112 if wide else 96)
    table = [struct.unpack_from('<IIIII', data, optional + optional_size + 40 * i + 8)
             for i in range(sections)]  # VirtualSize, VirtualAddress, SizeOfRawData, PointerToRawData, ...

    def offset(rva):
        for size, address, raw_size, raw, _ in table:
            if address <= rva < address + max(size, raw_size):
                return rva - address + raw
        raise ValueError('RVA outside sections')

    def text(rva):
        start = offset(rva)
        return data[start:data.index(b'\0', start)].decode('ascii', 'replace')

    def names(rva):
        step, high = (8, 1 << 63) if wide else (4, 1 << 31)
        found, at = set(), offset(rva)
        while (thunk := int.from_bytes(data[at:at + step], 'little')):
            found.add(f'#{thunk & 0xFFFF}' if thunk & high else text(thunk + 2))
            at += step
        return found

    result = {}
    rva = struct.unpack_from('<I', data, directories + 8)[0]  # directory 1: imports
    if rva:
        at = offset(rva)
        while (entry := struct.unpack_from('<IIIII', data, at)) != (0, 0, 0, 0, 0):
            original, _, _, name, first = entry
            result.setdefault(text(name).lower(), set()).update(names(original or first))
            at += 20
    rva = struct.unpack_from('<I', data, directories + 13 * 8)[0]  # directory 13: delay imports
    if rva and include_delayed:
        at = offset(rva)
        while (entry := struct.unpack_from('<8I', data, at))[1]:
            result.setdefault(text(entry[1]).lower(), set()).update(names(entry[4]))
            at += 32
    return result


def risky(path, allowed_delay=()):
    """(problems that stop loading on Windows 7, run-time string hits and ordinal imports to review)."""
    data = Path(path).read_bytes()
    problems, review = [], []
    direct = imports(data, include_delayed=False) if allowed_delay else {}
    for dll, functions in sorted(imports(data).items()):
        if unsupported_api_set(dll):
            if dll in allowed_delay and dll not in direct:
                review.append(f'delay-load of {dll}')
            else:
                problems.append(dll)
        problems.extend(f'{dll}!{name}' for name in sorted(functions & WIN8_PLUS))
        review.extend(f'{dll}!{name}' for name in sorted(functions) if name.startswith('#'))
    imported = {item.rsplit('!', 1)[-1] for item in problems}
    review.extend(f'run-time lookup of {name}' for name in sorted(WIN8_PLUS - imported) if name.encode() in data)
    return problems, review


def scan(folders, *, allowed_delay=None):
    allowed_delay = allowed_delay or {}
    bad = []
    for folder in folders:
        for path in sorted(Path(folder).rglob('*')):
            if path.suffix.lower() in ('.pyd', '.dll', '.exe') and path.is_file():
                problems, review = risky(path, allowed_delay.get(path, ()))
                if problems:
                    bad.append(path)
                    print('WIN7 FAIL', path, ', '.join(problems))
                elif review:
                    print('review   ', path, ', '.join(review))
    return bad


if __name__ == '__main__':
    sys.exit(1 if scan(sys.argv[1:]) else 0)
