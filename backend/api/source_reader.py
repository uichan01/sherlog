"""Bounded binary source reads. No full-file scan, hash or source mutation."""
import os
from pathlib import Path, PureWindowsPath
import stat

from parsing.catalog import root_dir
from parsing.engine import decode_line

BLOCK = 8192
LINE_LIMIT = 64 * 1024
CONTEXT_LIMIT = 1024 * 1024


class SourceChanged(Exception):
    pass


class SourceLineTooLarge(Exception):
    pass


def opened_path(stream, path):
    """Resolve the opened Windows handle too, so a junction swap cannot escape."""
    if os.name != 'nt':
        return path.resolve(strict=True)
    import ctypes
    from ctypes import wintypes
    import msvcrt

    final = ctypes.WinDLL('kernel32', use_last_error=True).GetFinalPathNameByHandleW
    final.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
    final.restype = wintypes.DWORD
    handle = msvcrt.get_osfhandle(stream.fileno())
    buffer = ctypes.create_unicode_buffer(32768)
    length = final(handle, buffer, len(buffer), 0)
    if not length or length >= len(buffer):
        raise PermissionError('Cannot verify source handle.')
    value = buffer.value
    if value.startswith('\\\\?\\UNC\\'):
        value = '\\\\' + value[8:]
    elif value.startswith('\\\\?\\'):
        value = value[4:]
    return Path(value)


def source_path(template, relative):
    # Check Windows syntax on every platform, including ADS, drive-relative and UNC paths.
    if (not relative or '\\' in relative or ':' in relative or
            PureWindowsPath(relative).is_absolute() or
            any(part in ('', '.', '..') for part in relative.split('/'))):
        raise PermissionError('Invalid relative source.')
    base = root_dir(template).resolve(strict=True)
    path = base.joinpath(*relative.split('/'))
    if not path.resolve(strict=True).is_relative_to(base):
        raise PermissionError('Source escapes root.')
    return base, path


def check_stat(value, size, mtime):
    if not stat.S_ISREG(value.st_mode):
        raise PermissionError('Source is not a regular file.')
    if value.st_size < size or (value.st_size == size and value.st_mtime != mtime):
        raise SourceChanged


def read_at(stream, start, length):
    stream.seek(start)
    data = stream.read(length)
    if len(data) != length:
        raise SourceChanged
    return data


def forward(stream, start, size, budget, count):
    """Return complete physical lines (including their terminators), plus omission."""
    position = start
    pending = b''
    lines = []
    consumed = 0
    while position < size and consumed < budget and len(lines) < count:
        take = min(BLOCK, size - position, budget - consumed)
        chunk = read_at(stream, position, take)
        position += take
        consumed += take
        pending += chunk
        while b'\n' in pending and len(lines) < count:
            end = pending.index(b'\n') + 1
            lines.append(pending[:end])
            pending = pending[end:]
    if position == size and pending and len(lines) < count:
        lines.append(pending)  # The stored EOF is also a complete snapshot boundary.
    omitted = len(lines) < count and position < size
    return lines, omitted


def backward(stream, end, budget, count):
    position = end
    data = b''
    while position > 0 and len(data) < budget:
        take = min(BLOCK, position, budget - len(data))
        position -= take
        data = read_at(stream, position, take) + data
        # One extra delimiter proves the oldest requested line is complete.
        if data.count(b'\n') > count:
            break
    pieces = data.split(b'\n')
    # DATA splits on LF only; lone CR is part of the physical line.
    lines = [piece + b'\n' for piece in pieces[:-1]]
    if position > 0 and lines:
        lines.pop(0)  # Could start in the middle of a multibyte character/line.
    chosen = lines[-count:] if count else []
    omitted = len(chosen) < count and position > 0
    return chosen, omitted


def excerpt(stream, *, offset, line_no, size, encodings, before, after):
    if offset < 0 or offset >= size or (offset and read_at(stream, offset - 1, 1) != b'\n'):
        raise SourceChanged
    target, omitted = forward(stream, offset, size, LINE_LIMIT, 1)
    if not target or omitted:
        raise SourceLineTooLarge
    remaining = CONTEXT_LIMIT - len(target[0])
    previous, truncated_before = backward(stream, offset, remaining, before) if before else ([], False)
    remaining -= sum(map(len, previous))
    following, truncated_after = forward(stream, offset + len(target[0]), size, remaining, after) if after else ([], False)
    lines = []
    for number, raw in enumerate(previous + target + following, line_no - len(previous)):
        text, _ = decode_line(raw.removesuffix(b'\n').rstrip(b'\r'), encodings)
        if number == 1:
            text = text.lstrip('\ufeff')
        lines.append({'line_no': number, 'text': text, 'is_target': number == line_no})
    return {'lines': lines, 'truncated_before': truncated_before, 'truncated_after': truncated_after}


def read_source(data):
    base, path = source_path(data['template'], data['source_file'])
    with path.open('rb') as stream:
        if not opened_path(stream, path).is_relative_to(base):
            raise PermissionError('Opened source escapes root.')
        initial = os.fstat(stream.fileno())
        check_stat(initial, data['size'], data['mtime'])
        result = excerpt(stream, **{key: data[key] for key in
                         ('offset', 'line_no', 'size', 'encodings', 'before', 'after')})
        final = os.fstat(stream.fileno())
        check_stat(final, data['size'], data['mtime'])
        current = path.stat()
        if (not path.resolve(strict=True).is_relative_to(base) or
                (current.st_dev, current.st_ino) != (final.st_dev, final.st_ino) or
                final.st_size < initial.st_size or
                (final.st_size == initial.st_size and final.st_mtime_ns != initial.st_mtime_ns)):
            raise SourceChanged
    return {**result, 'state': 'appended' if final.st_size > data['size'] else 'unchanged'}
