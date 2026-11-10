"""Assemble Windows binaries on Linux or Windows; never execute them while building.

Requires host Python >=3.12 with pip. The shipped interpreter has no pip/site hooks.
All destructive operations are confined to this checkout's .build directory.
"""
import argparse
from email.parser import BytesParser
import hashlib
from importlib import metadata
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / '.build'
CONFIG = ROOT / 'deploy/windows/python-runtime.json'
LOCK = ROOT / 'deploy/windows/requirements.lock'
PACKAGES = ('api', 'parsing', 'storage', 'analysis')
# -228: the BPE file tiktoken would fetch on the first AI analysis (gpt-4o family, ai/toby/provider.py).
# Shipped under the cache name tiktoken itself uses so the installed app never downloads it; tiktoken
# re-checks the same SHA256 when reading it.
TOKENIZERS = {'https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken':
              '446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d'}


def toby_runtime_sources():
    """Ship only Toby runtime modules, never evaluation logs or test fixtures."""
    return [ROOT / 'ai/__init__.py', *(ROOT / 'ai/toby').glob('*.py')]


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def inputs():
    paths = [CONFIG, LOCK, ROOT / '.python-version', ROOT / 'backend/requirements.txt', ROOT / 'backend/requirements.lock', Path(__file__)]
    for package in PACKAGES:
        paths.extend(path for path in (ROOT / 'backend' / package).rglob('*')
                     if path.is_file() and path.suffix in ('.py', '.json', '.sql')
                     and '__pycache__' not in path.parts and 'examples' not in path.parts
                     and path.name != 'bench.py')
    paths.extend(toby_runtime_sources())
    return {path.relative_to(ROOT).as_posix(): digest(path) for path in sorted(paths)}


def confined(path):
    """Refuse symlinks, source directories, .build itself and overlapping work roots."""
    path = path.absolute()
    if not path.resolve().is_relative_to(BUILD.resolve()) or len(path.relative_to(BUILD).parts) < 2:
        raise ValueError('Build output must be at least two levels below ' + str(BUILD))
    if any(parent.is_symlink() for parent in (path, *path.parents)):
        raise ValueError('Build output cannot traverse a symlink.')
    if path.resolve().is_relative_to((BUILD / 'download-cache').resolve()):
        raise ValueError('Build output cannot replace the download cache.')
    return path.resolve()


def pins(path):
    return dict(re.findall(r'^([A-Za-z0-9_.-]+)==([^\s;\\]+)', path.read_text(encoding='utf-8'), re.M))


def check_locks():
    expected = pins(ROOT / 'backend/requirements.lock')
    actual = pins(LOCK)
    if not expected or any(actual.get(name) != version for name, version in expected.items()):
        raise ValueError('Windows lock differs from backend runtime lock; regenerate it before building.')
    if any(expected.get(name) != version for name, version in pins(ROOT / 'backend/requirements.txt').items()):
        raise ValueError('Backend requirements changed without updating the runtime lock.')
    for line in LOCK.read_text(encoding='utf-8').splitlines():
        # Windows-only resolution must have evaluated markers on the target, not host.
        if line and not line.startswith(('#', ' ')) and (';' in line or not re.match(r'^[\w.-]+==', line)):
            raise ValueError('Windows lock must contain only exact, target-resolved requirements.')


def validate_runtime(config):
    if not re.fullmatch(r'3\.[0-9]+\.[0-9]+', config['version']):
        raise ValueError('Pin an exact stable CPython version.')
    abi = 'cp' + ''.join(config['version'].split('.')[:2])
    if config['abi'] != abi or config['implementation'] != 'cp' or config['platform'] != 'win_amd64':
        raise ValueError('Runtime version/ABI must describe standard-GIL CPython Windows x64.')
    if (ROOT / '.python-version').read_text(encoding='utf-8').strip() != config['version']:
        raise ValueError('Development/runtime Python version pins differ.')


def extract(archive, directory):
    """Validate all member paths before extracting any file."""
    with ZipFile(archive) as bundle:
        for item in bundle.infolist():
            name = PurePosixPath(item.filename)
            if name.is_absolute() or '..' in name.parts or '\\' in item.filename or ':' in item.filename:
                raise ValueError('Unsafe archive path.')
            if (item.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError('Archive symlinks are not supported.')
        bundle.extractall(directory)


def fetch(url, sha256, archive, offline, host, label):
    """Download once into the verified cache; --offline uses only the cache. The hash is always rechecked."""
    if not archive.exists():
        if offline:
            raise ValueError('Offline cache is missing ' + archive.name)
        if not url.startswith(host):
            raise ValueError(f'Unexpected {label} download host.')
        temporary = archive.with_suffix('.download')
        try:
            with urlopen(url, timeout=60) as response, temporary.open('wb') as output:
                shutil.copyfileobj(response, output)
            if digest(temporary) != sha256:
                raise ValueError(f'{label} SHA256 mismatch.')
            temporary.replace(archive)
        finally:
            temporary.unlink(missing_ok=True)
    if digest(archive) != sha256:
        raise ValueError(f'{label} SHA256 mismatch; remove the corrupt cached file.')
    return archive


def download_python(config, cache, offline):
    return fetch(config.get('url', ''), config['sha256'], cache / config['archive'], offline,
                 'https://www.python.org/ftp/python/', 'Python archive')


def tokenizer_files(cache, offline):
    """{cache name tiktoken uses (sha1 of the URL): verified cached file}."""
    return {hashlib.sha1(url.encode()).hexdigest(): fetch(url, sha256, cache / url.rsplit('/', 1)[1], offline,
                                                         'https://openaipublic.blob.core.windows.net/encodings/', 'Tokenizer')
            for url, sha256 in TOKENIZERS.items()}


def pip(*arguments):
    # --isolated ignores host pip environment/user configuration. All requirements
    # are exact and hashed; no Windows source distribution is built on the host.
    subprocess.run([sys.executable, '-m', 'pip', '--isolated', '--disable-pip-version-check',
                    *map(str, arguments)], check=True)


def wheel_inventory(wheels):
    result = []
    for path in sorted(wheels.glob('*.whl')):
        with ZipFile(path) as wheel:
            name = next(name for name in wheel.namelist() if name.endswith('.dist-info/METADATA'))
            info = BytesParser().parsebytes(wheel.read(name))
        result.append({'file': path.name, 'name': info['Name'], 'version': info['Version'], 'sha256': digest(path)})
    if len(result) != len(pins(LOCK)):
        raise ValueError('Expected exactly one wheel for every locked dependency.')
    return result


def notices(site, output):
    lines = ['# Bundled Python dependency notices', '',
             'Python license: [python/LICENSE.txt](python/LICENSE.txt).', '',
             'The complete distribution metadata and supplied license files remain under python/Lib/site-packages.', '',
             '| Package | Version | Declared license |', '| --- | --- | --- |']
    for distribution in sorted(metadata.distributions(path=[str(site)]), key=lambda item: item.metadata['Name']):
        info = distribution.metadata
        license_name = info.get('License-Expression') or info.get('License') or 'See distribution metadata'
        lines.append('| ' + ' | '.join((info['Name'], distribution.version, ' '.join(license_name.split()).replace('|', '/'))) + ' |')
    output.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def verify(output):
    manifest = json.loads((output / 'manifest.json').read_text(encoding='utf-8'))
    if manifest['inputs'] != inputs():
        raise ValueError('Backend bundle is stale; rebuild it from the current sources/locks.')
    actual = {path.relative_to(output).as_posix(): digest(path) for path in sorted(output.rglob('*'))
              if path.is_file() and path != output / 'manifest.json'}
    if actual != manifest['files']:
        raise ValueError('Backend bundle file inventory/SHA256 mismatch.')
    return manifest


def build(output, offline=False):
    output = confined(output)
    check_locks()
    config = json.loads(CONFIG.read_text(encoding='utf-8'))
    validate_runtime(config)
    output.parent.mkdir(parents=True, exist_ok=True)
    cache = BUILD / 'download-cache'
    cache.mkdir(parents=True, exist_ok=True)
    archive = download_python(config, cache, offline)
    tokenizers = tokenizer_files(cache, offline)
    with tempfile.TemporaryDirectory(prefix='backend-', dir=output.parent) as temporary:
        work = Path(temporary)
        wheels, bundle = work / 'wheels', work / 'bundle'
        wheels.mkdir(); bundle.mkdir()
        target = ['--platform', config['platform'], '--python-version', config['version'],
                  '--implementation', config['implementation'], '--abi', config['abi'], '--only-binary=:all:']
        source = ['--no-index', '--find-links', cache] if offline else ['--index-url', 'https://pypi.org/simple']
        pip('download', *target, '--no-deps', '--require-hashes', '-r', LOCK, '--dest', wheels, *source)
        inventory = wheel_inventory(wheels)
        for wheel in wheels.glob('*.whl'):
            shutil.copyfile(wheel, cache / wheel.name)
        python = bundle / 'python'
        extract(archive, python)
        site = python / 'Lib/site-packages'
        pip('install', *target, '--no-deps', '--no-compile', '--require-hashes', '--no-index',
            '--find-links', wheels, '--target', site, '-r', LOCK)
        # CLI wrappers refer to the build-host interpreter and are never used by
        # python -m api. Do not ship them (or host-dependent RECORD entries).
        for name in ('bin', 'Scripts'):
            scripts = site / name
            if scripts.is_dir():
                shutil.rmtree(scripts)
        for record in site.glob('*.dist-info/RECORD'):
            lines = record.read_text(encoding='utf-8').splitlines()
            record.write_text('\n'.join(line for line in lines if not line.startswith(('../bin/', '../Scripts/'))) + '\n', encoding='utf-8')
        # Deliberately omit import site: no registry/PYTHONPATH/user site/.pth hooks.
        stem = 'python' + ''.join(config['version'].split('.')[:2])
        if not (python / (stem + '._pth')).is_file() or not (python / (stem + '.zip')).is_file():
            raise ValueError('Python archive does not match the configured runtime version.')
        (python / (stem + '._pth')).write_text(stem + '.zip\n.\nLib/site-packages\n../app\n', encoding='utf-8')
        for relative in inputs():
            if relative.startswith('backend/') and relative.split('/')[1] in PACKAGES:
                destination = bundle / 'app' / Path(relative).relative_to('backend')
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / relative, destination)
            elif relative == 'ai/__init__.py' or (relative.startswith('ai/toby/')
                                                  and Path(relative).parent == Path('ai/toby')):
                destination = bundle / 'app' / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / relative, destination)
        (bundle / 'app/tiktoken_cache').mkdir(parents=True)
        for name, source in tokenizers.items():
            shutil.copyfile(source, bundle / 'app/tiktoken_cache' / name)
        shutil.copyfile(LOCK, bundle / 'requirements.lock')
        shutil.copyfile(CONFIG, bundle / 'python-runtime.json')
        notices(site, bundle / 'THIRD_PARTY_LICENSES.md')
        manifest = {'format': 1, 'target': 'win32-x64', 'python': config, 'wheels': inventory,
                    'inputs': inputs(), 'files': {path.relative_to(bundle).as_posix(): digest(path)
                    for path in sorted(bundle.rglob('*')) if path.is_file()}}
        (bundle / 'manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=True) + '\n', encoding='utf-8')
        verify(bundle)
        # Only the known generated output is replaceable. Re-check immediately
        # before deletion and never recursively touch a source/cache directory.
        confined(output)
        if output.exists():
            if not (output / 'manifest.json').is_file():
                raise ValueError('Refusing to replace an unrecognized output directory.')
            shutil.rmtree(output)
        bundle.replace(output)
    return verify(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=BUILD / 'windows/backend')
    parser.add_argument('--offline', action='store_true', help='Use only the verified local download cache.')
    parser.add_argument('--verify', action='store_true', help='Verify existing bundle and source freshness without downloads.')
    args = parser.parse_args()
    manifest = verify(args.output) if args.verify else build(args.output, args.offline)
    print(json.dumps({'output': str(args.output.resolve()), 'target': manifest['target'],
                      'python': manifest['python']['version'], 'wheels': len(manifest['wheels']),
                      'files': len(manifest['files'])}))


if __name__ == '__main__':
    main()
