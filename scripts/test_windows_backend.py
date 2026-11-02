"""Packaging boundaries: bad inputs must fail before creating a distributable."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

import build_windows_backend as builder


class WindowsBackendTests(unittest.TestCase):
    def setUp(self):
        directory = builder.BUILD / 'tests'
        directory.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=directory)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_archive_traversal_is_rejected_before_extracting_any_member(self):
        archive = self.root / 'bad.zip'
        for index, malicious in enumerate(('../outside.txt', 'C:/outside.txt', '..\\outside.txt', '/outside.txt')):
            with self.subTest(malicious=malicious):
                with ZipFile(archive, 'w') as stream:
                    stream.writestr('safe.txt', 'safe')
                    info = ZipInfo('placeholder')
                    info.filename = malicious  # Avoid ZipInfo normalizing Windows separators in the fixture.
                    stream.writestr(info, 'bad')
                output = self.root / ('extracted-' + str(index))
                with self.assertRaises(ValueError):
                    builder.extract(archive, output)
                self.assertFalse(output.exists())

    def test_output_cannot_replace_source_build_root_or_cache(self):
        for path in (builder.ROOT / 'backend', builder.BUILD, builder.BUILD / 'windows',
                     builder.BUILD / 'download-cache' / 'runtime'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                builder.confined(path)
        self.assertEqual(builder.confined(self.root / 'output'), self.root / 'output')

    def test_backend_lock_drift_fails(self):
        builder.check_locks()
        lock = self.root / 'requirements.lock'
        lock.write_text('fastapi==0.0.1\n', encoding='utf-8')
        with patch.object(builder, 'LOCK', lock), self.assertRaises(ValueError):
            builder.check_locks()

    def test_analysis_module_is_an_input_to_packaging_and_stale_checks(self):
        sources = builder.inputs()
        self.assertIn('backend/analysis/ordering.py', sources)
        self.assertIn('backend/analysis/__init__.py', sources)

    def test_toby_runtime_is_packaged_without_evaluation_logs(self):
        sources = builder.inputs()
        self.assertIn('ai/__init__.py', sources)
        self.assertIn('ai/toby/backend_bridge.py', sources)
        self.assertIn('ai/toby/incident_analyzer.py', sources)
        self.assertFalse(any(path.startswith('ai/toby/evaluation/') or
                             path.startswith('ai/toby/tests/') for path in sources))

    def test_runtime_rejects_a_wheel_abi_for_another_python_version(self):
        config = json.loads(builder.CONFIG.read_text(encoding='utf-8'))
        builder.validate_runtime(config)
        config['abi'] = 'cp312'
        with self.assertRaisesRegex(ValueError, 'ABI'):
            builder.validate_runtime(config)

    def test_runtime_rejects_a_different_development_version_pin(self):
        config = json.loads(builder.CONFIG.read_text(encoding='utf-8'))
        config['version'] = '3.14.9'
        with self.assertRaisesRegex(ValueError, 'version pins'):
            builder.validate_runtime(config)

    def test_cached_runtime_hash_is_checked_even_offline(self):
        archive = self.root / 'python.zip'
        archive.write_bytes(b'corrupt')
        with self.assertRaisesRegex(ValueError, 'SHA256'):
            builder.download_python({'archive': archive.name, 'sha256': '0' * 64}, self.root, True)

    def test_bundle_verification_rejects_mutation_extra_file_and_stale_sources(self):
        output = self.root / 'bundle'
        output.mkdir()
        payload = output / 'app.py'
        payload.write_bytes(b'print(1)')
        manifest = {'inputs': {'source': 'fixed'}, 'files': {'app.py': hashlib.sha256(payload.read_bytes()).hexdigest()}}
        (output / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
        with patch.object(builder, 'inputs', return_value={'source': 'fixed'}):
            builder.verify(output)
            (output / 'unexpected.db').write_bytes(b'do not ship user data')
            with self.assertRaisesRegex(ValueError, 'inventory'):
                builder.verify(output)
            (output / 'unexpected.db').unlink()
            payload.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'inventory'):
                builder.verify(output)
        with patch.object(builder, 'inputs', return_value={'source': 'changed'}), self.assertRaisesRegex(ValueError, 'stale'):
            builder.verify(output)


if __name__ == '__main__':
    unittest.main()
