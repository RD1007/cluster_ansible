"""Local builds must preserve private scratch and never replace shared results."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
import contextlib
import io
import shlex
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('build_local', ROOT / 'roles/apptainer/files/build_local.py')
BUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD)


class LocalBuildTests(unittest.TestCase):
    def test_build_preparation_preserves_recipe_and_creates_mounts_before_post(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            work = root / 'work'
            work.mkdir()
            rootfs = work / 'rootfs'
            rootfs.mkdir()
            definition = root / 'build.def'
            original = ('Bootstrap: scratch\n\n%setup\n'
                        '    printf original > "$APPTAINER_ROOTFS/original"\n\n%post\n    true\n')
            definition.write_text(original)
            prepared = BUILD.definition_with_mountpoints(definition, work, [(root, '/data', 'ro')])
            script = prepared.read_text().split('%setup\n', 1)[1].split('%post\n', 1)[0]
            env = dict(os.environ, APPTAINER_ROOTFS=str(rootfs))
            BUILD.subprocess.run(['/bin/sh', '-c', script], env=env, check=True)
            self.assertTrue((rootfs / 'data').is_dir())
            self.assertEqual((rootfs / 'original').read_text(), 'original')
            self.assertEqual(definition.read_text(), original)
            self.assertEqual(prepared.stat().st_mode & 0o777, 0o600)

    def test_bind_arguments_and_mountpoints_support_files_and_directories(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'input with spaces'
            source.mkdir()
            file = root / 'config.txt'
            file.write_text('input')
            sandbox = root / 'sandbox'
            sandbox.mkdir()
            bindings = BUILD.parse_binds([f'{source}:/work:ro', f'{file}:/opt/config.txt'])
            BUILD.prepare_mountpoints(sandbox, bindings)
            self.assertTrue((sandbox / 'work').is_dir())
            self.assertTrue((sandbox / 'opt/config.txt').is_file())
            self.assertIn(f'{source}:/work:ro', BUILD.bind_arguments(bindings))
            self.assertEqual(file.read_text(), 'input')

    def test_bind_destinations_cannot_escape_or_mask_managed_tmp(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sandbox = root / 'sandbox'
            sandbox.mkdir()
            outside = root / 'outside'
            outside.mkdir()
            (sandbox / 'escape').symlink_to(outside)
            with self.assertRaises(ValueError):
                BUILD.prepare_mountpoints(sandbox, [(root, '/escape/child', 'rw')])
            self.assertFalse((outside / 'child').exists())
            for destination in ['/tmp', '/tmp/child', '/var/tmp', '/proc', '/', '/a/../b']:
                with self.assertRaises(ValueError):
                    BUILD.parse_binds([f'{root}:{destination}'])

    def test_native_command_and_helper_shell_use_the_same_prepared_binds(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            work = root / 'build-test'
            work.mkdir(mode=0o700)
            sandbox = work / 'sandbox'
            sandbox.mkdir()
            bindings = [(root, '/work', 'ro')]
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                BUILD.shell(sandbox, {'builds': root}, {}, bindings, prepare_only=True)
            native = shlex.split(output.getvalue().strip())
            with patch.object(BUILD.subprocess, 'run') as run:
                BUILD.shell(sandbox, {'builds': root}, {}, bindings)
            self.assertEqual(native, run.call_args.args[0])
            self.assertIn(f'{root}:/work:ro', native)
            self.assertTrue((sandbox / 'work').is_dir())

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
            for command, _ in calls:
                self.assertIn(f'{sandbox.parent}/container-tmp:/tmp', command)
                self.assertIn(f'{sandbox.parent}/container-var-tmp:/var/tmp', command)
            self.assertEqual(sandbox.parent.stat().st_mode & 0o777, 0o700)
            self.assertEqual((sandbox.parent / 'container-tmp').stat().st_mode & 0o7777, 0o1777)

    def test_container_temp_rejects_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / 'target'
            target.mkdir(mode=0o700)
            (root / 'container-tmp').symlink_to(target)
            with self.assertRaises(ValueError):
                BUILD.container_temp_binds(root)
            self.assertEqual(target.stat().st_mode & 0o777, 0o700)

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
