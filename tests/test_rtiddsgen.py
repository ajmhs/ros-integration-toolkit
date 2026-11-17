import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import rtiddsgen
from cfgx.cfgsettings import CfgSettings
from idlp import idltypex


RECORDS = [[
    ('type-id', 'Example', 'example_msgs', 'msg', '', '[]', '[]', ''),
    [('member-id', 'value', 'int32', '', '', '2', '', '', '', 'sample comment')],
]]

FAKE_GENERATOR = '''import json, os, pathlib, sys
args = sys.argv[1:]
out = pathlib.Path(args[args.index("-d") + 1])
out.mkdir(parents=True, exist_ok=True)
(out / "invocation.json").write_text(json.dumps({
    "args": args, "home": os.environ["NDDSHOME"], "cwd": os.getcwd(),
    "stdin": sys.stdin.read(),
}))
print("x" * 300000)
print("stderr message", file=sys.stderr)
if "-fail" in args:
    sys.exit(7)
'''


class GeneratorTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.home = self.root / 'Connext installation'
        (self.home / 'lib/archB').mkdir(parents=True)
        (self.home / 'lib/archA').mkdir()
        (self.home / 'lib/ordinary-file').write_text('')
        (self.home / 'bin').mkdir()
        self.launcher = self.home / 'bin' / ('rtiddsgen.exe' if os.name == 'nt' else 'rtiddsgen')
        self.launcher.write_text('#!{}\n{}'.format(sys.executable, FAKE_GENERATOR))
        self.launcher.chmod(0o755)
        self.output = self.root / 'export space'

    def job(self, parameters=rtiddsgen.DEFAULT_PARAMETERS, filename='types.idl'):
        return rtiddsgen.prepare_job(self.home, 'archA', parameters, self.output, filename)

    def set_version(self, version):
        (self.home / 'rti_versions.xml').write_text(
            '<rti><host><base_version>{}</base_version></host></rti>'.format(version))

    def test_python_product_version_threshold_and_unknown_metadata(self):
        for version, available in (
                ('7.1.9', False), ('7.2.0', True), ('7.2.0.0', True),
                ('7.7.0.1', True), ('7.10.0', True), ('6.99.99', False),
                ('', False), ('unknown', False), ('7.2', False)):
            with self.subTest(version=version):
                self.set_version(version)
                installation = rtiddsgen.discover(manual_home=str(self.home))
                self.assertEqual(installation.python_available, available)
                self.assertEqual(installation.architectures, ('archA', 'archB'))
        metadata = self.home / 'rti_versions.xml'
        metadata.write_text('<rti>')
        self.assertIn('could not be established', rtiddsgen.discover(manual_home=str(self.home)).message)
        metadata.unlink()
        self.assertFalse(rtiddsgen.discover(manual_home=str(self.home)).python_available)
        self.set_version('7.7.0')
        with patch('rtiddsgen.ET.parse', side_effect=PermissionError('metadata unreadable')):
            installation = rtiddsgen.discover(manual_home=str(self.home))
        self.assertIn('metadata unreadable', installation.message)
        self.assertFalse(installation.python_available)

    def python_job(self, parameters=rtiddsgen.PYTHON_PARAMETERS):
        return rtiddsgen.prepare_job(
            self.home, 'universal', parameters, self.output, 'types.idl', python=True)

    def test_python_synthetic_target_defaults_validation_and_revalidation(self):
        self.set_version('7.2.0')
        (self.home / 'lib/archA').rmdir()
        (self.home / 'lib/archB').rmdir()
        job = self.python_job()
        self.assertEqual(list(job.command[1:-1]), [
            '-language', 'Python', '-platform', 'universal', '-example', 'universal',
            '-create', 'typefiles', '-d', 'python',
        ])
        self.assertEqual(job.cwd, self.output / 'universal')
        self.assertEqual(job.output, job.cwd / 'python')
        for parameters in ('-language Java -d python', '-LANGUAGE=Java -d python',
                           '-platform other -d python', '-d ../escape', '-example other -d python'):
            with self.subTest(parameters=parameters), self.assertRaises(ValueError):
                self.python_job(parameters)
        self.set_version('7.1.9')
        with patch('rtiddsgen.subprocess.Popen') as popen:
            result = rtiddsgen.run_job(job, RECORDS, False, lambda text: None)
        popen.assert_not_called()
        self.assertIn('7.2.0', result.error)
        self.assertFalse(job.cwd.exists())

    @unittest.skipIf(os.name == 'nt', 'POSIX fake launcher')
    def test_python_execution_namespace_logs_and_partial_files(self):
        self.set_version('7.7.0.1')
        for namespace in (False, True):
            with self.subTest(namespace=namespace):
                result = rtiddsgen.run_job(
                    self.python_job(), RECORDS, namespace, lambda text: None)
                self.assertEqual(result.returncode, 0)
                self.assertFalse(result.error)
                idl = self.output / 'universal/types.idl'
                self.assertEqual('module dds_' in idl.read_text(), namespace)
                invocation = json.loads((idl.parent / 'python/invocation.json').read_text())
                self.assertEqual(invocation['args'][0:6],
                                 ['-language', 'Python', '-platform', 'universal', '-example', 'universal'])
                self.assertIn('Exit code: 0', result.log.read_text())
        result = rtiddsgen.run_job(
            self.python_job(rtiddsgen.PYTHON_PARAMETERS + ' -fail'), RECORDS, False, lambda text: None)
        self.assertEqual(result.returncode, 7)
        self.assertTrue((self.output / 'universal/python/invocation.json').is_file())

    def test_discovery_environment_fallback_manual_and_failures(self):
        with patch.dict(os.environ, {'NDDSHOME': str(self.home)}):
            self.assertEqual(rtiddsgen.discover().architectures, ('archA', 'archB'))
            with patch.object(Path, 'iterdir', side_effect=PermissionError('cannot enumerate')):
                with self.assertRaises(PermissionError):
                    rtiddsgen.discover()
        with patch.dict(os.environ, {'NDDSHOME': str(self.root / 'missing')}):
            self.assertEqual(rtiddsgen.discover(str(self.home)).home, self.home)
            self.assertIsNone(rtiddsgen.discover().home)
            self.assertEqual(rtiddsgen.discover(manual_home=str(self.home)).home, self.home)
        with patch.dict(os.environ, {'NDDSHOME': ''}):
            self.assertIsNone(rtiddsgen.discover().home)
        empty = self.root / 'empty/lib'
        empty.mkdir(parents=True)
        self.assertEqual(rtiddsgen.discover(manual_home=str(empty.parent)).architectures, ())

    def test_default_arguments_and_native_quoting(self):
        job = self.job()
        self.assertEqual(list(job.command[1:-1]), [
            '-language', 'C++11', '-platform', 'archA', '-example', 'archA',
            '-create', 'makefiles', '-create', 'typefiles', '-d', 'c++11',
        ])
        self.assertFalse(self.output.exists())
        args, destination = rtiddsgen.parse_parameters(
            '-language Java -d "output space" -I "${CONNEXTDDS_ARCH}/include"', 'archB', windows=False)
        self.assertEqual(destination, 'output space')
        self.assertEqual(args[-1], 'archB/include')
        windows_arguments = ['-d', 'output space', '-I', 'C:\\directory name\\',
                             '-DNAME="quoted"', '', 'caf\u00e9', 'a\\\\\\"b']
        encoded = subprocess.list2cmdline(windows_arguments)
        self.assertEqual(rtiddsgen._split_windows(encoded), windows_arguments)
        for windows in (True, False):
            with self.assertRaises(ValueError):
                rtiddsgen.parse_parameters('-d "unclosed', 'archA', windows=windows)
        self.assertEqual(self.job('-language Java -d output').command[2], 'Java')
        self.assertIn('-D', self.job('-D EXAMPLE=1 -d output').command)

    def test_reject_invalid_parameters_filenames_and_escapes(self):
        for parameters in ('', '-d', '-d -language Java', '-d a -d b',
                           '-d ""', '-platform other -d a', '-example other -d a',
                           '-PLATFORM=other -d a', '-d ${UNKNOWN}', '-d ../outside',
                           '-d a\n-language Java'):
            with self.subTest(parameters=parameters), self.assertRaises(ValueError):
                self.job(parameters)
        for filename in ('', '.', '..', '../out', 'a\\b', 'NUL.idl', 'bad?.idl', 'x.'):
            with self.subTest(filename=filename), self.assertRaises(ValueError):
                self.job(filename=filename)
        with self.assertRaises(ValueError):
            self.job('-d "{}"'.format(self.root / 'outside'))
        job = self.job('-d "{}"'.format(self.output / 'archA/inside'))
        self.assertEqual(job.output, self.output / 'archA/inside')
        job.cwd.mkdir(parents=True)
        (job.cwd / 'escape').symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.job('-d escape/subdir')
        (job.cwd / 'types.idl').symlink_to(self.root / 'outside.idl')
        with self.assertRaises(ValueError):
            self.job()

    def test_missing_target_launcher_and_unwritable_paths(self):
        with self.assertRaises(ValueError):
            rtiddsgen.prepare_job(self.home, 'missing', rtiddsgen.DEFAULT_PARAMETERS, self.output, 'types')
        with patch('rtiddsgen.os.access', return_value=False), self.assertRaises(ValueError):
            self.job()
        self.launcher.unlink()
        with self.assertRaises(ValueError):
            self.job()

    def test_windows_native_and_verified_java_layout(self):
        executable = self.home / 'bin/rtiddsgen.exe'
        executable.touch()
        self.assertEqual(rtiddsgen.launcher_command(self.home, [], windows=True), [str(executable)])
        executable.unlink()
        (self.home / 'bin/rtiddsgen.bat').touch()
        with patch.dict(os.environ, {'JREHOME': ''}):
            with self.assertRaises(ValueError):
                rtiddsgen.launcher_command(self.home, [], windows=True)
            java = self.home / 'resource/app/jre/x64Win64/bin/java.exe'
            java.parent.mkdir(parents=True)
            java.touch()
            jar = self.home / 'resource/app/lib/java/rtiddsgen2.jar'
            jar.parent.mkdir(parents=True)
            jar.touch()
            resources = self.home / 'resource/app/app_support/rtiddsgen'
            resources.mkdir(parents=True)
            with patch('rtiddsgen.platform.machine', return_value='AMD64'):
                command = rtiddsgen.launcher_command(self.home, [], windows=True)
                python_command = rtiddsgen.launcher_command(
                    self.home, ['-language', 'Python', '-platform', 'universal'], windows=True)
            self.assertEqual(command[0], str(java))
            self.assertEqual(python_command, command)
            self.assertEqual(command[-2:], ['-jar', str(jar)])
            self.assertIn('-DNDDS_RESOURCE_DIR={}'.format(resources), command)
            self.assertNotIn('cmd.exe', command)

    @unittest.skipIf(os.name == 'nt', 'POSIX fake launcher; Windows command layout tested separately')
    def test_execution_success_nonzero_and_complete_logs(self):
        for fail in (False, True):
            with self.subTest(fail=fail):
                parameters = rtiddsgen.DEFAULT_PARAMETERS + (' -fail' if fail else '')
                job = self.job(parameters)
                emitted = []
                result = rtiddsgen.run_job(job, RECORDS, False, emitted.append)
                self.assertEqual(result.returncode, 7 if fail else 0)
                self.assertFalse(result.error)
                log = result.log.read_text()
                self.assertIn('x' * 300000, log)
                self.assertIn('stderr message', log)
                self.assertIn('Exit code: {}'.format(result.returncode), log)
                invocation = json.loads((job.output / 'invocation.json').read_text())
                self.assertEqual(invocation['home'], str(self.home))
                self.assertEqual(invocation['cwd'], str(job.cwd))
                self.assertEqual(invocation['stdin'], '')
                self.assertEqual(invocation['args'], list(job.command[1:]))
                self.assertNotIn('dds_', job.idl.read_text())
                self.assertTrue(any('IDL exported' in text for text in emitted))

    def test_revalidation_and_idl_write_failure_prevent_launch(self):
        job = self.job()
        with patch('rtiddsgen.idltypex.export_idl_type_file', side_effect=OSError('disk full')):
            with patch('rtiddsgen.subprocess.Popen') as popen:
                result = rtiddsgen.run_job(job, RECORDS, True, lambda text: None)
            popen.assert_not_called()
        self.assertIn('disk full', result.error)
        self.assertIn('disk full', result.log.read_text())
        self.launcher.unlink()
        with patch('rtiddsgen.subprocess.Popen') as popen:
            result = rtiddsgen.run_job(job, RECORDS, True, lambda text: None)
            popen.assert_not_called()
        self.assertIn('launcher', result.error)

    def test_new_conflict_after_confirmation_prevents_launch(self):
        job = self.job()
        job.cwd.mkdir(parents=True)
        job.idl.write_text('created after confirmation')
        with patch('rtiddsgen.subprocess.Popen') as popen:
            result = rtiddsgen.run_job(job, RECORDS, False, lambda text: None)
            popen.assert_not_called()
        self.assertIn('confirm again', result.error)
        self.assertEqual(job.idl.read_text(), 'created after confirmation')

    def test_launch_failure_is_logged_and_idl_retained(self):
        job = self.job()
        with patch('rtiddsgen.subprocess.Popen', side_effect=OSError('launch failed')):
            result = rtiddsgen.run_job(job, RECORDS, True, lambda text: None)
        self.assertIsNone(result.returncode)
        self.assertIn('launch failed', result.log.read_text())
        self.assertIn('module dds_', job.idl.read_text())

    @unittest.skipIf(os.name == 'nt', 'POSIX fake launcher')
    def test_log_write_failure_is_reported_without_stopping_generator(self):
        create_log = tempfile.NamedTemporaryFile

        def failing_log(*args, **kwargs):
            handle = create_log(*args, **kwargs)
            original_write = handle.write

            def write(text):
                if text.startswith('x'):
                    raise OSError('log disk full')
                return original_write(text)

            handle.write = write
            return handle

        with patch('rtiddsgen.tempfile.NamedTemporaryFile', side_effect=failing_log):
            result = rtiddsgen.run_job(self.job(), RECORDS, False, lambda text: None)
        self.assertEqual(result.returncode, 0)
        self.assertIn('log disk full', result.error)

    def test_atomic_idl_preserves_existing_file_on_failure(self):
        target = self.root / 'types.idl'
        target.write_text('original')
        with patch('idlp.idltypex.os.replace', side_effect=OSError('replace failed')):
            with self.assertRaises(OSError):
                idltypex.export_idl_type_file(RECORDS, str(target), ddsNamespace=False)
        self.assertEqual(target.read_text(), 'original')
        self.assertEqual(list(self.root.glob('.idl-*.tmp')), [])
        idltypex.export_idl_type_file(RECORDS, str(target), ddsNamespace=True)
        self.assertIn('module dds_', target.read_text())

    def test_settings_upgrade_and_persistence(self):
        config_path = self.root / 'trg-config.json'
        config_path.write_text(json.dumps({'lastLoadedDbFiles': [], 'unrelated': 'preserve'}))
        config = CfgSettings(self.root)
        self.assertEqual(config.cfgVal['rtiddsgenParameters'], rtiddsgen.DEFAULT_PARAMETERS)
        self.assertEqual(config.cfgVal['rtiddsgenPythonParameters'], rtiddsgen.PYTHON_PARAMETERS)
        config.cfgVal['connextHome'] = str(self.home)
        config.cfgVal['rtiddsgenParameters'] = '-language Java -d output'
        config.cfgVal['rtiddsgenPythonParameters'] = '-create typefiles -d python-output'
        config.updateFile()
        reopened = CfgSettings(self.root)
        self.assertEqual(reopened.cfgVal['unrelated'], 'preserve')
        self.assertEqual(reopened.cfgVal['connextHome'], str(self.home))
        self.assertEqual(reopened.cfgVal['rtiddsgenParameters'], '-language Java -d output')
        self.assertEqual(reopened.cfgVal['rtiddsgenPythonParameters'], '-create typefiles -d python-output')


class HeadlessConverterTests(unittest.TestCase):
    def test_standalone_without_tkinter_or_connext(self):
        repository = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'ros/example_msgs/msg'
            source.mkdir(parents=True)
            (source / 'Child.msg').write_text('int32 value\n')
            (source / 'Parent.msg').write_text('example_msgs/Child child\n')
            services = source.parent / 'srv'
            services.mkdir()
            (services / 'Query.srv').write_text('int32 request\n---\nint32 response\n')
            actions = source.parent / 'action'
            actions.mkdir()
            (actions / 'Move.action').write_text('int32 goal\n---\nint32 result\n---\nint32 feedback\n')
            for enabled in (True, False):
                output = root / ('dds' if enabled else 'plain')
                # -S plus an import blocker proves the converter needs neither
                # site-packages nor Tkinter nor the generator module.
                bootstrap = (
                    "import sys, runpy; "
                    "sys.path.insert(0, {repository!r}); "
                    "sys.modules['tkinter'] = None; sys.modules['rtiddsgen'] = None; "
                    "sys.argv = [{script!r}, {output!r}, {enabled!r}]; "
                    "runpy.run_path({script!r}, run_name='__main__')"
                ).format(repository=str(repository), script=str(repository / 'scan_headless.py'),
                         output=str(output), enabled=str(enabled).lower())
                environment = os.environ.copy()
                environment.pop('NDDSHOME', None)
                environment['AMENT_PREFIX_PATH'] = str(root / 'ros')
                result = subprocess.run(
                    [sys.executable, '-S', '-c', bootstrap], cwd=root,
                    env=environment, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                child = (output / 'example_msgs/Child.idl').read_text()
                parent = (output / 'example_msgs/Parent.idl').read_text()
                self.assertIn('int32 value;', child)
                self.assertEqual('module dds_' in child, enabled)
                qualified = 'example_msgs::msg::{}Child_ child;'.format('dds_::' if enabled else '')
                self.assertIn(qualified, parent)
                for name, member in (
                        ('Query_Request', 'request'), ('Query_Response', 'response'),
                        ('Move_Goal', 'goal'), ('Move_Result', 'result'),
                        ('Move_Feedback', 'feedback')):
                    text = (output / 'example_msgs' / (name + '.idl')).read_text()
                    self.assertIn('int32 {};'.format(member), text)
                    self.assertEqual('module dds_' in text, enabled)


if __name__ == '__main__':
    unittest.main()
