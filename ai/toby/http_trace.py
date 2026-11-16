"""Local AI HTTP exchange capture. Bodies are exact bytes; auth headers are redacted."""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4


def _folder() -> Path | None:
    root = os.environ.get('SHERLOG_DEBUG_LOG_DIR')
    return Path(root) / 'ai-http' if root else None


def _write(path: Path, data: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(data)


def _safe_headers(headers) -> bytes:
    lines = []
    for key, value in headers.items():
        if key.lower() in {'authorization', 'proxy-authorization', 'cookie', 'set-cookie', 'x-api-key'}:
            value = '[REDACTED]'
        lines.append(f'{key}: {value}\r\n')
    return ''.join(lines).encode('utf-8', errors='replace')


def start(url: str, headers, body: bytes) -> str | None:
    """Record before network I/O so timeouts still have a request record."""
    folder = _folder()
    if folder is None:
        return None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        name = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '-' + uuid4().hex
        target = urlsplit(url)
        headers = dict(headers)
        if not any(key.lower() == 'content-length' for key in headers):
            headers['Content-Length'] = str(len(body))
        request = (f'POST {target.path or "/"}{"?" + target.query if target.query else ""} HTTP/1.1\r\n'
                   f'Host: {target.netloc}\r\n').encode('utf-8')
        request += _safe_headers(headers) + b'\r\n' + body
        _write(folder / (name + '.request.http'), request)
        return name
    except OSError:
        return None


def finish(name: str | None, status: int, headers, body: bytes) -> None:
    if not name or (folder := _folder()) is None:
        return
    try:
        response = f'HTTP/1.1 {status}\r\n'.encode('ascii') + _safe_headers(headers) + b'\r\n' + body
        _write(folder / (name + '.response.http'), response)
    except OSError:
        pass


def failed(name: str | None, error: BaseException | str) -> None:
    if not name or (folder := _folder()) is None:
        return
    try:
        label = error if isinstance(error, str) else type(error).__name__
        _write(folder / (name + '.error.txt'), label.encode('ascii', errors='replace'))
    except OSError:
        pass
