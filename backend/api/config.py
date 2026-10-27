"""The session arrives over the parent's private input pipe, never argv."""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal


@dataclass(frozen=True)
class LocalConfig:
    session_token: str = field(repr=False)
    result_directory: Path | None = None
    sqlite_synchronous: Literal['FULL', 'NORMAL'] = 'FULL'

    def __post_init__(self):
        token = self.session_token
        if not isinstance(token, str) or not 32 <= len(token) <= 512 or not token.isascii() or not all(33 <= ord(c) <= 126 for c in token):
            raise ValueError('Session must contain 32 to 512 printable ASCII characters.')
        if self.sqlite_synchronous not in ('FULL', 'NORMAL'):
            raise ValueError('SQLite synchronous must be FULL or NORMAL.')
