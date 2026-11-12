"""Build the complete portable Win7 x64 app from verified local archives."""
import argparse
from hashlib import sha1
from pathlib import Path
import json
import shutil
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from build_win7_profile import PYTHON, TOKENIZER, TOKENIZER_URL, WHEELS, cached
from build_windows_backend import BUILD, ROOT, PACKAGES, confined, digest, extract, toby_runtime_sources
from win7_annotations import lower_types
from win7_imports import scan


ELECTRON = ('electron-v22.3.27-win32-x64.zip', 'ad723ed7dad32f9459f7a9de1fd6d718cf713c4809c2431503bea62ce8f786e6')
SQLITE = ('sqlite-dll-win-x64-3450300.zip', '3bebc5c6ea28198c9c94107e46aaf03762a9a0af0f66c984b80ce18f5b89e21f')
APP_WHEELS = {
    'anyio-4.5.2-py3-none-any.whl': 'c011ee36bc1e8ba40e5a81cb9df91925c218fe9b778554e0b56a21e1b5d4716f',
    'click-8.1.8-py3-none-any.whl': '63c132bbbed01578a06712a2d1f497bb62d9c1c0d329b7903a866228027263b2',
    'exceptiongroup-1.2.2-py3-none-any.whl': '3111b9d131c238bec2f8f516e123e14ba243563fb135d3fe885990585aa7795b',
    'fastapi-0.115.12-py3-none-any.whl': 'e94613d6c05e27be7ffebdd6ea5f388112e5e430c8f7d6494a9d1d88d43e814d',
    'h11-0.16.0-py3-none-any.whl': '63cf8bbe7522de3bf65932fda1d9c2772064ffb3dae62d55932da54b31cb6c86',
    'httpcore-1.0.9-py3-none-any.whl': '2d400746a40668fc9dec9810239072b40b4484b640a8c38fd654a024c7a1bf55',
    'httpx-0.28.1-py3-none-any.whl': 'd909fcccc110f8c7faf814ca82a9a4d816bc5a6dbfea25d6591d6985b8ba59ad',
    'sniffio-1.3.1-py3-none-any.whl': '2f6da418d1f1e0fddd844478f41680e794e6051915791a034ff65e5f100525a2',
    'starlette-0.44.0-py3-none-any.whl': '19edeb75844c16dcd4f9dd72f22f9108c1539f3fc9c4c88885654fef64f85aea',
    'uvicorn-0.32.1-py3-none-any.whl': '82ad92fd58da0d12af7482ecdb5f2470a04c9c9a53ced65b9bbb4a205377602e',
}
NAME = 'SHERLOG-Win7-x64'
# These are delay-only optional WinRT imports in the pinned official Electron 22 binary.
ELECTRON_DELAY_IMPORTS = {'api-ms-win-core-winrt-l1-1-0.dll', 'api-ms-win-core-winrt-string-l1-1-0.dll'}


def copy_backend_source(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.suffix == '.py':
        destination.write_text(lower_types(source.read_text(encoding='utf-8-sig')), encoding='utf-8')
    else:
        shutil.copyfile(source, destination)


def build_backend(cache, bundle):
    python = bundle / 'python'
    extract(cached(cache, *PYTHON), python)
    with ZipFile(cached(cache, *SQLITE)) as archive:
        (python / 'sqlite3.dll').write_bytes(archive.read('sqlite3.dll'))
    for name, hash_value in (WHEELS | APP_WHEELS).items():
        extract(cached(cache / 'wheels', name, hash_value), python / 'Lib/site-packages')
    # _pth enables isolated site processing for our compatibility startup module.
    (python / 'python38._pth').write_text('python38.zip\n.\nLib/site-packages\n../app\nimport site\n', encoding='ascii')
    shutil.copyfile(ROOT / 'scripts/win7_sitecustomize.py', python / 'sitecustomize.py')
    for package in PACKAGES:
        directory = ROOT / 'backend' / package
        for source in directory.rglob('*'):
            if source.is_file() and source.suffix in ('.py', '.json', '.sql') and not (
                {'__pycache__', 'examples'} & set(source.parts) or source.name == 'bench.py'
            ):
                copy_backend_source(source, bundle / 'app' / package / source.relative_to(directory))
    for source in toby_runtime_sources():
        copy_backend_source(source, bundle / 'app' / source.relative_to(ROOT))
    tokenizers = bundle / 'app/tiktoken_cache'
    tokenizers.mkdir(exist_ok=True)
    shutil.copyfile(cached(cache, *TOKENIZER[:2]), tokenizers / sha1(TOKENIZER_URL.encode()).hexdigest())
    if scan([python]):
        raise ValueError('The Win7 backend contains unsupported native imports.')


def package(cache, backend, output):
    output.mkdir(parents=True, exist_ok=True)
    frontend = ROOT / 'frontend'
    app_version = json.loads((frontend / 'package.json').read_text(encoding='utf-8'))['version']
    with tempfile.TemporaryDirectory(prefix='desktop-', dir=output) as directory:
        folder = Path(directory) / NAME
        extract(cached(cache, *ELECTRON), folder)
        (folder / 'electron.exe').rename(folder / 'SHERLOG.exe')
        resources = folder / 'resources'
        (resources / 'default_app.asar').unlink(missing_ok=True)
        app = resources / 'app'
        shutil.copytree(frontend / 'out-win7', app / 'out')
        shutil.copytree(backend, resources / 'backend', ignore=shutil.ignore_patterns('__pycache__'))
        (app / 'package.json').write_text(json.dumps({
            'name': 'sherlog-win7', 'productName': 'SHERLOG Win7', 'version': app_version, 'main': 'out/main/index.js',
        }), encoding='utf-8')
        shutil.copyfile(frontend / 'THIRD_PARTY_LICENSES.md', app / 'THIRD_PARTY_LICENSES.md')
        shutil.copyfile(ROOT / 'docs/WIN7_DESKTOP.md', folder / 'README.md')
        if scan([folder], allowed_delay={folder / 'SHERLOG.exe': ELECTRON_DELAY_IMPORTS}):
            raise ValueError('The Win7 desktop archive contains unsupported native imports.')
        result = output / (NAME + '.zip')
        partial = result.with_suffix('.partial')
        with ZipFile(partial, 'w', ZIP_DEFLATED, compresslevel=3) as archive:
            for path in sorted(folder.rglob('*')):
                if path.is_file():
                    archive.write(path, path.relative_to(folder.parent).as_posix())
        partial.replace(result)
    (output / 'SHA256SUMS.txt').write_text(f'{digest(result)}  {result.name}\n', encoding='ascii')
    print(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', required=True, type=Path)
    parser.add_argument('--output', type=Path, default=BUILD / 'win7/desktop')
    parser.add_argument('--backend-only', action='store_true')
    parser.add_argument('--backend', type=Path, default=BUILD / 'win7/backend')
    args = parser.parse_args()
    backend = confined(args.backend)
    if args.backend_only:
        build_backend(args.cache, backend)
    else:
        package(args.cache, backend, confined(args.output))


if __name__ == '__main__':
    main()
