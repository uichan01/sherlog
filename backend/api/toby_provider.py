"""Cancellable process ownership around the unchanged synchronous Toby engine."""
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import queue
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

from pydantic import BaseModel

from api.toby_adapter import TobyStorageAdapter
from api.analysis_provider import AnalysisInputInvalid
from ai.toby.failures import TobyFailure


class TobyPlan(BaseModel):
    model: str
    prompt_version: str
    context_version: str
    tokenizer_version: str
    rounds: int
    input_version: str = 'toby-native-input-v6-alarm-baseline'
    search_memory_version: str = 'observed-search-memory-v1'
    search_ledger: bool = True
    input_tokens: int = 0  # Each dynamic request is counted by the worker before transmission.
    output_tokens: int = 3000


class TobyProvider:
    engine = 'toby'
    timeout_s = 600
    prompt_version = 'toby-v4-alarm-outcome-v1'
    context_version = 'toby-v1'  # Also used as the stored public validation schema version.

    def __init__(self, *, base_url, model, count_tokens, tokenizer_version, rounds=10, api_key=None):
        if not callable(count_tokens) or not tokenizer_version or not 1 <= rounds <= 20:
            raise ValueError('Toby requires a configured tokenizer and search budget.')
        self.base_url, self.model = base_url, model
        self.count_tokens, self.tokenizer_version, self.rounds = count_tokens, tokenizer_version, rounds
        self._connection_key = api_key

    def metadata(self):
        return TobyPlan(model=self.model, prompt_version=self.prompt_version,
                    context_version=self.context_version, tokenizer_version=self.tokenizer_version,
                    rounds=self.rounds)

    async def explain(self, database, context, deadline, *, progress=None):
        stop = threading.Event()
        task = asyncio.create_task(asyncio.to_thread(self._explain, database, context, deadline, stop, progress))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            stop.set()
            try:
                await asyncio.shield(task)
            except (TimeoutError, ValueError):
                pass
            raise

    def _explain(self, database, context, deadline, stop, progress=None):
        if progress:
            progress('preparing_input', 5)
        def runner(db, incident, normal, **options):
            if stop.is_set() or time.monotonic() >= deadline:
                raise TimeoutError()
            with tempfile.TemporaryDirectory(prefix='sherlog-toby-') as temp:
                folder = Path(temp)
                with closing(sqlite3.connect(folder / 'snapshot.db')) as target:
                    db.backup(target)
                (folder / 'input.json').write_text(json.dumps(dict(incident=incident, normal=normal,
                    base_url=self.base_url, model=self.model, rounds=self.rounds, deadline=deadline), ensure_ascii=False), encoding='utf-8')
                env = os.environ.copy()
                # Source-tree and packaged imports use explicit application paths.
                backend = Path(__file__).resolve().parents[1]
                env['PYTHONPATH'] = os.pathsep.join((str(backend), str(backend.parent)))
                options = dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               text=True, encoding='utf-8', env=env)
                if os.name == 'nt':
                    options['creationflags'] = subprocess.CREATE_NO_WINDOW
                process = subprocess.Popen([sys.executable, '-m', 'api.toby_worker', str(folder)], **options)
                if progress:
                    progress('searching', 15, 1, self.rounds)
                lines = queue.Queue()
                def reader():
                    for line in process.stdout:
                        lines.put(line)
                thread = threading.Thread(target=reader, daemon=True)
                thread.start()
                try:
                    # Credentials stay on the owned private pipe, never in the snapshot,
                    # audit, command line or process environment. None retains CLI auth.
                    process.stdin.write(json.dumps({'type': 'auth', 'api_key': self._connection_key}) + '\n')
                    process.stdin.flush()
                    while process.poll() is None:
                        if stop.is_set() or time.monotonic() >= deadline:
                            raise TimeoutError()
                        try:
                            message = json.loads(lines.get(timeout=.05))
                        except queue.Empty:
                            continue
                        if progress:
                            user = message['messages'][-1]['content']
                            match = re.search(r'\[ROUND (\d+)/(\d+)\]\s*$', user)
                            if match:
                                number, total = map(int, match.groups())
                                progress('searching', min(80, 20 + int(60 * (number - 1) / max(1, total))), number, total)
                            else:
                                progress('judging', 85)
                        try:
                            tokens = self.count_tokens(message['model'], message['messages'])
                        except TobyFailure:
                            raise
                        except Exception:
                            raise TobyFailure('AI_TOKENIZER_FAILED') from None
                        if type(tokens) is not int or tokens < 0:
                            raise TobyFailure('AI_TOKENIZER_FAILED')
                        if stop.is_set():
                            raise TimeoutError()
                        process.stdin.write(json.dumps(dict(tokens=tokens)) + '\n')
                        process.stdin.flush()
                    if process.returncode:
                        error_file = folder / 'error.json'
                        code = 'AI_WORKER_FAILED'
                        if error_file.exists() and error_file.stat().st_size < 1024:
                            try:
                                code = json.loads(error_file.read_text(encoding='utf-8')).get('code', code)
                            except (ValueError, AttributeError):
                                pass
                        raise TobyFailure(code)
                    result_file = folder / 'result.json'
                    if result_file.stat().st_size > 16 * 1024 * 1024:
                        raise TobyFailure('EVIDENCE_BUDGET_EXCEEDED')
                    result = json.loads(result_file.read_text(encoding='utf-8'))
                    if progress:
                        progress('validating', 92)
                    return result
                finally:
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=5)
                    thread.join(timeout=2)
                    process.stdin.close()
                    process.stdout.close()
        from ai.toby.input_quality import TobyInputError
        try:
            return TobyStorageAdapter(database).analyze(context.job_id, context.incident_id,
                base_url=self.base_url, model=self.model, rounds=self.rounds, run_analysis=runner)
        except TobyInputError as error:
            raise AnalysisInputInvalid(str(error)) from error
