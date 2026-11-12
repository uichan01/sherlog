"""Program-only debug log (-556): one JSON line per event under $SHERLOG_DEBUG_LOG_DIR.

The desktop app sets the folder (%APPDATA%/SHERLOG/logs) for the backend and every child it starts;
the Windows 7 tool's .bat sets <tool>/logs. Without the variable nothing is written.

Only codes, counts, durations, versions and exception types with our code positions go in. Callers must
never pass log text, file or folder names, paths, profile rules, AI address/key/model/prompt/response or
exception messages; exception() keeps no message by construction. Runs on Python 3.8 (the Windows 7 tool).
"""
import json
import logging
import os
import re
import sys
import threading
import traceback
from datetime import datetime

DIR_ENV = 'SHERLOG_DEBUG_LOG_DIR'
MAX_BYTES = 20 * 1024 * 1024  # per day; the app logs failures and state changes only, a normal day is a few KB
OURS = {'api', 'parsing', 'storage', 'analysis', 'toby', 'backend'}
CODE = re.compile(r'[A-Za-z][A-Za-z0-9_.-]{0,63}')
_lock = threading.Lock()


def event(name, **fields):
    """Fields must be codes, counts, numbers or booleans; anything else is written as its type name."""
    _write(dict(ev=name, **fields))


def exception(where, error=None, **fields):
    """Exception type, OS error numbers and frames (our file, line, function); never the message."""
    _write(dict(ev='exception', where=where, chain=chain(error or sys.exc_info()[1]), **fields))


def code(value):
    """A program code as is; anything else (free text, Korean, paths) as 'other'."""
    return value if isinstance(value, str) and CODE.fullmatch(value) else 'other'


def chain(error):
    items, seen = [], set()
    while isinstance(error, BaseException) and id(error) not in seen and len(items) < 5:
        seen.add(id(error))
        item = {'type': type(error).__qualname__}
        for name in ('errno', 'winerror', 'code', 'status', 'encoding', 'start'):
            value = getattr(error, name, None)
            if type(value) is int or (isinstance(value, str) and CODE.fullmatch(value)):
                item[name] = value
        item['frames'] = [_frame(frame) for frame in traceback.extract_tb(error.__traceback__)[-20:]]
        items.append(item)
        # `raise ... from None` only hides the context from printing; the root cause is still what we need.
        reason = getattr(error, 'reason', None)
        error = error.__cause__ or error.__context__ or (reason if isinstance(reason, BaseException) else None)
    return items


def _frame(frame):
    parts = frame.filename.replace('\\', '/').split('/')
    # The install folder can hold the Windows user name: keep only the package folder and file name.
    return ['/'.join(parts[-2:]) if len(parts) > 1 and parts[-2] in OURS else parts[-1], frame.lineno, frame.name]


def _write(record):
    directory = os.environ.get(DIR_ENV)
    if not directory:
        return
    try:
        now = datetime.now().astimezone()
        record = dict(t=now.isoformat(timespec='milliseconds'), pid=os.getpid(),
                      proc=os.path.basename(sys.argv[0]) if sys.argv and sys.argv[0] else '-', **record)
        line = (json.dumps(record, ensure_ascii=False, separators=(',', ':'),
                           default=lambda value: type(value).__name__) + '\n').encode('utf-8')
        path = os.path.join(directory, now.strftime('sherlog-debug-%Y%m%d.log'))
        with _lock:
            os.makedirs(directory, exist_ok=True)
            try:
                if os.path.getsize(path) + len(line) > MAX_BYTES:
                    return
            except OSError:
                pass  # no file yet
            # shortcut: processes append without a shared lock; two lines written in the same instant can
            # interleave on Windows. Acceptable for a debug log; use a lock file if lines ever go missing.
            with open(path, 'ab') as out:
                out.write(line)
    except Exception:
        pass  # Debug logging must never change what the program does.


class Handler(logging.Handler):
    """Our 'sherlog.*' messages are written; other libraries only by place (their text can hold paths or URLs)."""
    def emit(self, record):
        fields = dict(level=record.levelname, logger=record.name)
        if record.name.startswith('sherlog'):
            try:
                fields['msg'] = record.getMessage()
            except Exception:
                fields['msg'] = '?'
        else:
            fields['at'] = [os.path.basename(record.pathname), record.lineno, record.funcName]
        if record.exc_info and record.exc_info[1] is not None:
            fields['chain'] = chain(record.exc_info[1])
        event('log', **fields)


def install():
    """Warnings and errors of every logger, profile-proposal diagnostics and uncaught exceptions."""
    if not os.environ.get(DIR_ENV):
        return
    handler = Handler()
    handler.addFilter(lambda record: record.levelno >= logging.WARNING or record.name.startswith('sherlog.profile_proposal'))
    root = logging.getLogger()
    if not root.handlers:
        root.addHandler(logging.lastResort)  # keep printing warnings as before: any handler disables lastResort
    root.addHandler(handler)
    proposal = logging.getLogger('sherlog.profile_proposal')
    if proposal.getEffectiveLevel() > logging.INFO:
        proposal.setLevel(logging.INFO)
    previous = sys.excepthook

    def uncaught(kind, error, trace):
        exception('uncaught', error)
        previous(kind, error, trace)
    sys.excepthook = uncaught
    previous_thread = threading.excepthook

    def uncaught_thread(arguments):
        exception('uncaught_thread', arguments.exc_value)
        previous_thread(arguments)
    threading.excepthook = uncaught_thread
