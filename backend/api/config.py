"""The session arrives over the parent's private input pipe, never argv."""
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit


def printable(value, low, high):
    return isinstance(value, str) and low <= len(value) <= high and value.isascii() and all(33 <= ord(c) <= 126 for c in value)


@dataclass(frozen=True)
class AiConnection:
    """Full OpenAI-compatible request URL (GMS or vLLM, -542); no path is appended.

    The key never leaves this object in repr/logs.

    The in-house LLM is plain http with no key, reachable from approved IPs only (mentor MM 2026-11-04, -287), so
    http is accepted; a key is only sent over https or to loopback.
    """
    base_url: str
    model: str
    api_key: str = field(default='', repr=False)

    def __post_init__(self):
        if not printable(self.base_url, 1, 2048):
            raise ValueError('AI base URL is invalid.')
        url = urlsplit(self.base_url)
        loopback = url.hostname in ('127.0.0.1', '::1', 'localhost')
        if not url.hostname or url.username or url.password or url.query or url.fragment or \
                url.scheme not in ('http', 'https'):
            raise ValueError('AI base URL must be http(s) without credentials or a query.')
        if not isinstance(self.model, str) or not 1 <= len(self.model) <= 200 or \
                self.model != self.model.strip() or not self.model.isascii() or \
                not all(32 <= ord(c) <= 126 for c in self.model):
            raise ValueError('AI model is invalid.')
        if self.api_key != '' and not printable(self.api_key, 1, 1024):
            raise ValueError('AI key is invalid.')
        if self.api_key and url.scheme == 'http' and not loopback:
            raise ValueError('An AI key is only sent over https (or http to loopback).')


@dataclass(frozen=True)
class LocalConfig:
    session_token: str = field(repr=False)
    result_directory: Path | None = None
    sqlite_synchronous: Literal['FULL', 'NORMAL'] = 'FULL'
    ai: AiConnection | None = None
    default_profile: bool = False  # -310: the app and the preview put the built-in profile into an empty store

    def __post_init__(self):
        if not printable(self.session_token, 32, 512):
            raise ValueError('Session must contain 32 to 512 printable ASCII characters.')
        if self.sqlite_synchronous not in ('FULL', 'NORMAL'):
            raise ValueError('SQLite synchronous must be FULL or NORMAL.')
        if self.ai is not None and not isinstance(self.ai, AiConnection):
            raise ValueError('AI connection is invalid.')
