"""-554: the AI profile provider must find DATA's check worker in the Windows bundle layout too."""
from pathlib import Path
import shutil
import subprocess
import sys


def test_check_worker_is_found_when_backend_packages_and_ai_sit_side_by_side(tmp_path):
    # scripts/build_windows_backend.py copies backend/<package> to app/<package> and ai/ to app/ai.
    repo = Path(__file__).resolve().parents[2]
    app = tmp_path / 'app'
    skip = shutil.ignore_patterns('__pycache__')
    for package in ('api', 'parsing', 'storage', 'analysis'):
        shutil.copytree(repo / 'backend' / package, app / package, ignore=skip)
    shutil.copytree(repo / 'ai', app / 'ai', ignore=skip)
    code = ('import sys; sys.path.insert(0, sys.argv[1]); '
            'from ai.toby.profile_provider import CHECK_WORKER; print(CHECK_WORKER)')
    result = subprocess.run([sys.executable, '-I', '-c', code, str(app)], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    worker = Path(result.stdout.strip())
    assert worker == (app / 'api' / 'proposal_check_worker.py').resolve()
    assert worker.is_file()
