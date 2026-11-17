"""Local builds must preserve private scratch and never replace shared results."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('build_local', ROOT / 'roles/apptainer/files/build_local.py')
BUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD)


class LocalBuildTests(unittest.TestCase):
    def test_private_directory_rejects_symlink_and_public_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            private = BUILD.private_directory(root / 'private', os.getuid())
            (root / 'link').symlink_to(private)
            with self.assertRaises(ValueError):
                BUILD.private_directory(root / 'link', os.getuid())
            private.chmod(0o755)
            with self.assertRaises(ValueError):
                BUILD.private_directory(private, os.getuid())

    def test_refuses_existing_destination_before_building(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            definition = root / 'build.def'
            definition.write_text('Bootstrap: scratch\n')
            output = root / 'existing.sif'
            output.write_bytes(b'original')
            with patch.object(BUILD.subprocess, 'run') as run:
                with self.assertRaises(ValueError):
                    BUILD.build(definition, output, False, {'builds': root}, {})
                run.assert_not_called()
            self.assertEqual(output.read_bytes(), b'original')

    def test_publication_uses_local_build_and_preserves_relative_file_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            definition = root / 'build.def'
            definition.write_text('Bootstrap: scratch\n')
            output = root / 'result.sif'
            calls = []

            def run(command, **kwargs):
                calls.append((command, kwargs))
                if '--sandbox' in command:
                    Path(command[-2]).mkdir()
                else:
                    Path(command[-2]).write_bytes(b'finished-image')

            with patch.object(BUILD.subprocess, 'run', side_effect=run):
                sandbox = BUILD.build(definition, output, False, {'builds': root}, {})
            self.assertTrue(sandbox.is_dir())
            self.assertEqual(output.read_bytes(), b'finished-image')
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)
            self.assertTrue(all('cwd' not in kwargs for _, kwargs in calls))
            self.assertTrue(all(Path(kwargs['env']['APPTAINER_TMPDIR']).is_relative_to(root)
                                for _, kwargs in calls))

    def test_concurrent_output_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            definition = root / 'build.def'
            definition.write_text('Bootstrap: scratch\n')
            output = root / 'result.sif'

            def run(command, **kwargs):
                if '--sandbox' in command:
                    Path(command[-2]).mkdir()
                else:
                    Path(command[-2]).write_bytes(b'new-image')
                    output.write_bytes(b'concurrent-result')

            with patch.object(BUILD.subprocess, 'run', side_effect=run):
                with self.assertRaises(FileExistsError):
                    BUILD.build(definition, output, False, {'builds': root}, {})
            self.assertEqual(output.read_bytes(), b'concurrent-result')


if __name__ == '__main__':
    unittest.main()
