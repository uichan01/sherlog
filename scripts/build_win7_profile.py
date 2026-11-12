"""Assemble the Windows 7 AI profile tool (-551) from a verified local cache; no download, nothing executed.

python scripts/build_win7_profile.py --cache <folder>   → .build/win7/profile/sherlog-win7-profile.zip
The cache holds python-3.8.10-embed-amd64.zip, the wheels below and o200k_base.tiktoken (docs/WIN7_PROFILE_TOOL.md).
Every .pyd/.dll is scanned for Windows 8/10-only imports (scripts/win7_imports.py); a hit stops the build.
"""
import argparse
import hashlib
from pathlib import Path
import shutil
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from build_windows_backend import BUILD, PACKAGES, ROOT, TOKENIZERS, confined, digest, extract, toby_runtime_sources
from win7_imports import scan

PYTHON = ('python-3.8.10-embed-amd64.zip', 'abbe314e9b41603dde0a823b76f5bbbe17b3de3e5ac4ef06b759da5466711271')
# Last builds before Rust 1.78 (May 2024) made Rust extensions require Windows 10 (ProcessPrng).
WHEELS = {
    'annotated_types-0.7.0-py3-none-any.whl': '1f02e8b43a8fbbc3f3e0d4f0f4bfc8131bcb4eebe8849b8e5c773f3a1c582a53',
    'certifi-2026.10.23-py3-none-any.whl': 'e9b54de76e530bb6cf0ccd036787103acb58fd42ba930ea8bf948ddbaa2f61d1',
    'charset_normalizer-3.5.2-cp37-abi3-win_amd64.whl': '9f56f72050826f63dcee7a7f55b0a77168cb3bfc553fd405e7f8f9ece75a4036',
    'eval_type_backport-0.4.0-py3-none-any.whl': 'ad5e2a8db71b6696a56eafb938b0f5a337d3217f256b8e158b469422b4772b20',
    'idna-3.15-py3-none-any.whl': '048adeaf8c2d788c40fee287673ccaa74c24ffd8dcf09ffa555a2fbb59f10ac8',
    'pydantic-2.7.1-py3-none-any.whl': 'e029badca45266732a9a79898a15ae2e8b14840b1eabbb25844be28f0b33f3d5',
    'pydantic_core-2.18.2-cp38-none-win_amd64.whl': 'd91cb5ea8b11607cc757675051f61b3d93f15eca3cefb3e6c704a5d6e8440f4e',
    'regex-2024.11.6-cp38-cp38-win_amd64.whl': 'bb8f74f2f10dbf13a0be8de623ba4f9491faf58c24064f32b65679b021ed0001',
    'requests-2.32.4-py3-none-any.whl': '27babd3cda2a6d50b30443204ee89830707d396671944c998b5975b031ac2b2c',
    'tiktoken-0.6.0-cp38-cp38-win_amd64.whl': '168d718f07a39b013032741867e789971346df8e89983fe3c0ef3fbd5a0b1cb9',
    'typing_extensions-4.13.2-py3-none-any.whl': 'a439e7c04b49fec3e5d3e2beaa21755cadbbdc391694e28ccdd36ca4a1408f8c',
    'urllib3-2.2.3-py3-none-any.whl': 'ca899ca043dcb1bafa3e262d73aa25c465bfb49e0bd9dd5d59f1d0acba2f8fac',
}
# The same pinned BPE file the app bundle ships (one source of truth for its hash).
(TOKENIZER_URL, TOKENIZER_SHA256), = TOKENIZERS.items()
TOKENIZER = (TOKENIZER_URL.rsplit('/', 1)[1], TOKENIZER_SHA256, TOKENIZER_URL)
# -556: program-only debug log next to the tool (logs\sherlog-debug-YYYYMMDD.log); setlocal keeps it out of the console
RUN = ('@echo off\r\nsetlocal\r\nset "SHERLOG_DEBUG_LOG_DIR=%~dp0logs"\r\n'
       '"%~dp0python\\python.exe" -s -B -X utf8 "%~dp0app\\backend\\profile_tool.py" %*\r\n')
NAME = 'sherlog-win7-profile'


def cached(cache, name, sha256):
    path = cache / name
    if not path.is_file() or digest(path) != sha256:
        raise ValueError(f'{name}: missing from the cache or SHA256 mismatch.')
    return path


def sources():
    """Backend packages as the app bundle ships them, plus the tool and the AI runtime modules."""
    paths = [path for package in PACKAGES for path in (ROOT / 'backend' / package).rglob('*')
             if path.is_file() and path.suffix in ('.py', '.json', '.sql') and '__pycache__' not in path.parts
             and 'examples' not in path.parts and path.name != 'bench.py']
    return [*paths, ROOT / 'backend/profile_tool.py', *toby_runtime_sources()]


def build(cache, output):
    output = confined(output)
    python_zip = cached(cache, *PYTHON)
    wheels = [cached(cache / 'wheels', name, sha256) for name, sha256 in WHEELS.items()]
    tokenizer = cached(cache, *TOKENIZER[:2])
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='win7-', dir=output) as temporary:
        bundle = Path(temporary) / NAME
        extract(python_zip, bundle / 'python')
        for wheel in wheels:
            extract(wheel, bundle / 'lib')
        # Paths only; no `import site`, so no registry, user site or .pth hooks.
        (bundle / 'python/python38._pth').write_text('python38.zip\n.\n..\\lib\n..\\app\\backend\n..\\app\n', encoding='ascii')
        for path in sources():
            # app/backend/... and app/ai/... keep the repository layout ai/toby/profile_provider.py resolves its worker from
            destination = bundle / 'app' / path.relative_to(ROOT)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, destination)
        cache_dir = bundle / 'app/backend/tiktoken_cache'  # api.ai_providers.BUNDLED_TOKENIZERS
        cache_dir.mkdir(parents=True)
        shutil.copyfile(tokenizer, cache_dir / hashlib.sha1(TOKENIZER[2].encode()).hexdigest())
        (bundle / 'sherlog_profile.bat').write_bytes(RUN.encode('ascii'))
        shutil.copyfile(ROOT / 'docs/WIN7_PROFILE_TOOL.md', bundle / 'WIN7_PROFILE_TOOL.md')
        if scan([bundle]):
            raise ValueError('A bundled binary imports a Windows 8/10-only API; see WIN7 FAIL above.')
        archive = output / (NAME + '.zip')
        partial = archive.with_suffix('.partial')
        with ZipFile(partial, 'w', ZIP_DEFLATED) as target:
            for path in sorted(bundle.rglob('*')):
                if path.is_file():
                    target.write(path, path.relative_to(bundle.parent).as_posix())
        partial.replace(archive)
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True, help='Folder with the verified Python, wheels and tokenizer.')
    parser.add_argument('--output', type=Path, default=BUILD / 'win7' / 'profile')
    args = parser.parse_args()
    archive = build(args.cache, args.output)
    print(archive, f'{archive.stat().st_size / 1024 / 1024:.1f} MiB', digest(archive))


if __name__ == '__main__':
    sys.exit(main())
