"""Backend-only distributions must start without importing optional Toby code."""
import subprocess
import sys
from pathlib import Path


def test_backend_starts_without_ai_package(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    script = '''
import importlib.abc
import sys
from pathlib import Path

class NoAI(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'ai' or fullname.startswith('ai.'):
            raise ModuleNotFoundError("No module named 'ai'")

sys.meta_path.insert(0, NoAI())
sys.path.insert(0, sys.argv[1])
from fastapi.testclient import TestClient
from api.app import create_app
from api.config import LocalConfig

app = create_app(LocalConfig(session_token='a' * 64, result_directory=Path(sys.argv[2])))
with TestClient(app, base_url='http://127.0.0.1', headers={'X-Sherlog-Session': 'a' * 64}) as client:
    response = client.get('/api/health')
    assert response.status_code == 200, response.text
    assert response.json()['status'] == 'ok'
    assert not any(name == 'ai' or name.startswith('ai.') for name in sys.modules)
print('backend-only startup passed')
'''
    result = subprocess.run([sys.executable, '-I', '-c', script, str(backend), str(tmp_path)],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert 'backend-only startup passed' in result.stdout
