"""CPython 3.8 runtime compatibility, loaded by the Win7 bundle only."""
import asyncio
import contextvars
from functools import partial
from pathlib import PurePath
import sqlite3


async def to_thread(function, /, *args, **kwargs):
    context = contextvars.copy_context()
    call = partial(context.run, function, *args, **kwargs)
    return await asyncio.get_running_loop().run_in_executor(None, call)


def is_relative_to(path, *other):
    try:
        path.relative_to(*other)
    except ValueError:
        return False
    return True


asyncio.to_thread = to_thread
asyncio.TimeoutError = asyncio.exceptions.TimeoutError = TimeoutError
PurePath.is_relative_to = is_relative_to

# Python 3.8 exposes authorizer codes but omits SQLite's result-code names.
for name, value in {
    'PERM': 3, 'BUSY': 5, 'LOCKED': 6, 'READONLY': 8, 'INTERRUPT': 9, 'IOERR': 10, 'CORRUPT': 11,
    'FULL': 13, 'CANTOPEN': 14, 'CONSTRAINT': 19, 'AUTH': 23, 'NOTADB': 26,
}.items():
    setattr(sqlite3, 'SQLITE_' + name, value)
