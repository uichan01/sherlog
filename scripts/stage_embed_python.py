"""Windows 설치파일에 넣을 Python과 백엔드를 frontend/embed/에 모은다 (S15P31B107-99 B안).

어느 OS에서든 실행된다: Windows용 embeddable Python과 win_amd64 wheel만 받는다.
  python scripts/stage_embed_python.py
  cd frontend && npm run package:win:installer
결과 구조 (electron-builder extraResources가 resources/ 아래로 복사):
  embed/python/   python.exe + Lib/site-packages (requirements.lock 전체)
  embed/backend/  api · parsing · storage · analysis 소스와 데이터 파일
"""
import io
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

PYTHON = '3.12.10'  # 3.12의 마지막 Windows 바이너리 배포. 팀 측정 환경 3.12와 맞춤
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'frontend' / 'embed'


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    python, backend = OUT / 'python', OUT / 'backend'
    url = f'https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip'
    with urllib.request.urlopen(url) as response:
        zipfile.ZipFile(io.BytesIO(response.read())).extractall(python)
    # ._pth가 있으면 sys.path는 이 목록뿐이다: PYTHONPATH · 사용자 site · 현재 폴더를 보지 않는다.
    # ..\backend가 있어야 `python.exe -m api`와 spawn 작업자가 백엔드 패키지를 찾는다.
    pth = next(python.glob('python3*._pth'))
    pth.write_text('\r\n'.join([f'{pth.stem}.zip', '.', r'Lib\site-packages', r'..\backend', '']), 'ascii')
    subprocess.run([sys.executable, '-m', 'pip', 'install', '--quiet', '--disable-pip-version-check',
                    '--no-deps', '--only-binary=:all:', '--platform', 'win_amd64', '--implementation', 'cp',
                    '--python-version', PYTHON.rsplit('.', 1)[0], '--target', str(python / 'Lib' / 'site-packages'),
                    '-r', str(ROOT / 'backend' / 'requirements.lock')], check=True)
    for package in sorted((ROOT / 'backend').iterdir()):
        if package.name != 'tests' and (package / '__init__.py').exists():
            shutil.copytree(package, backend / package.name, ignore=shutil.ignore_patterns('__pycache__'))
    print(f'PASS: Python {PYTHON} + {len(list((python / "Lib" / "site-packages").glob("*.dist-info")))} packages '
          f'+ backend {sorted(p.name for p in backend.iterdir())} -> {OUT.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
