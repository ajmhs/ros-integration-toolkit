import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import tkinter as tk

from cfgx.cfgsettings import CfgSettings
from scan_ui import TypeRepoUI
from test_rtiddsgen import FAKE_GENERATOR, RECORDS
import rtiddsgen
from xmlp import configtemplates


class GeneratorUITests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.home = self.root / 'Connext'
        (self.home / 'lib/archA').mkdir(parents=True)
        (self.home / 'bin').mkdir()
        launcher = self.home / 'bin' / ('rtiddsgen.exe' if os.name == 'nt' else 'rtiddsgen')
        launcher.write_text('#!{}\nimport time\ntime.sleep(0.15)\n{}'.format(sys.executable, FAKE_GENERATOR))
        launcher.chmod(0o755)
        self.config = CfgSettings(self.root)
        self.config.cfgVal['reloadLastDbOnStartup'] = False
        environment = patch.dict(os.environ, {'NDDSHOME': str(self.home)})
        environment.start()
        self.addCleanup(environment.stop)
        config_patch = patch('scan_ui.cfgsettings.CfgSettings', return_value=self.config)
        config_patch.start()
        self.addCleanup(config_patch.stop)
        try:
            self.app = TypeRepoUI()
        except tk.TclError as exc:
            self.skipTest('Tk display unavailable: {}'.format(exc))
        self.addCleanup(self.app.destroy)
        self.app.withdraw()
        self.app.update_idletasks()
        self.app.exportPathValue.set(str(self.root / 'exports'))
        self.select_generator()

    def select_generator(self):
        self.label = 'IDL + RTIDDSGen (archA)'
        self.app.cboxExportType.set(self.label)
        self.app.comboboxExportTypeChanged()
        self.app.exportFileNameValue.set('types.idl')

    def test_discovery_refresh_and_idl_only_preview(self):
        self.assertNotIn('idlcmake', self.app.exportArgLabels)
        self.assertIn(self.label, self.app.cboxExportType['values'])
        self.app.refreshConnextInstallations()
        self.assertEqual(self.app.cboxExportType.get(), self.label)
        (self.home / 'lib/archA').rmdir()
        self.app.refreshConnextInstallations()
        self.assertEqual(self.app.cboxExportType.get(), self.app.exportArgLabels['idl'])
        self.assertIn('Previous target unavailable', self.app.connextStatus.get())
        self.assertEqual(self.app.buttonExpTypeInfo['text'], 'Create file')
        self.assertFalse(self.app.generatorFrame.winfo_ismapped())

    def test_confirmation_refusal_and_existing_file_warnings(self):
        job = rtiddsgen.prepare_job(
            self.home, 'archA', rtiddsgen.DEFAULT_PARAMETERS,
            self.app.exportPathValue.get(), 'types.idl')
        with patch('scan_ui.messagebox.askyesno', return_value=False) as confirm:
            self.app.startGeneratorExport(RECORDS, True)
        confirm.assert_called_once()
        self.assertFalse(job.cwd.exists())
        job.output.mkdir(parents=True)
        job.idl.write_text('original')
        (job.output / 'keep').write_text('existing')
        with patch('scan_ui.messagebox.askyesno', return_value=False) as confirm:
            self.app.startGeneratorExport(RECORDS, True)
        self.assertIn('Replace existing input IDL', confirm.call_args.args[1])
        self.assertIn('nonempty output directory', confirm.call_args.args[1])
        self.assertEqual(job.idl.read_text(), 'original')
        self.assertEqual((job.output / 'keep').read_text(), 'existing')

    def test_empty_selection_and_missing_launcher(self):
        with patch.object(self.app, 'getListOfSelectedTypeIds', return_value=[]):
            with patch('scan_ui.messagebox.showerror') as error:
                self.app.exportDataTypeFile()
        error.assert_called_once()
        (self.home / 'bin' / ('rtiddsgen.exe' if os.name == 'nt' else 'rtiddsgen')).unlink()
        self.app.comboboxExportTypeChanged()
        self.assertIn('disabled', self.app.buttonExpTypeInfo.state())
        self.assertIn(self.label, self.app.cboxExportType['values'])

    def test_reset_and_manual_installation_persist(self):
        self.app.generatorParameters.set('-language Java -d output')
        self.app.saveGeneratorSettings()
        self.assertIn('Java', CfgSettings(self.root).cfgVal['rtiddsgenParameters'])
        self.app.resetGeneratorParameters()
        self.assertEqual(self.config.cfgVal['rtiddsgenParameters'], rtiddsgen.DEFAULT_PARAMETERS)
        with patch('scan_ui.fd.askdirectory', return_value=str(self.home)):
            self.app.chooseConnextInstallation()
        self.assertEqual(CfgSettings(self.root).cfgVal['connextHome'], str(self.home))

    def test_xml_template_directory_persistence_and_reset(self):
        self.app.cboxExportType.set(self.app.exportArgLabels['recsvc'])
        self.app.comboboxExportTypeChanged()
        self.assertTrue(self.app.xmlTemplateFrame.grid_info())
        with patch('scan_ui.fd.askdirectory', return_value=str(self.root)):
            self.app.chooseXmlTemplateDirectory()
        self.assertEqual(CfgSettings(self.root).cfgVal['xmlTemplateDirectory'], str(self.root))
        self.assertEqual(self.app.xmlTemplateDirectory.get(), str(self.root))
        self.app.setXmlTemplateDirectory('')
        self.assertEqual(CfgSettings(self.root).cfgVal['xmlTemplateDirectory'], '')
        self.assertEqual(self.app.xmlTemplateDirectory.get(), str(configtemplates.TEMPLATE_DIRECTORY))
        del self.config.cfgVal['xmlTemplateDirectory']
        self.config.updateFile()
        self.assertEqual(CfgSettings(self.root).cfgVal['xmlTemplateDirectory'], '')
        self.select_generator()
        self.assertFalse(self.app.xmlTemplateFrame.grid_info())

    def test_xml_exports_report_validation_and_custom_template_errors(self):
        (self.root / 'exports').mkdir()
        selected = [['type-id', 'Example', 'example_msgs', 'unused']]
        with patch.object(self.app, 'getListOfSelectedTypeIds', return_value=selected):
            with patch.object(self.app, 'getTypesFromDatabase', return_value=RECORDS):
                with patch('scan_ui.messagebox.showerror') as error:
                    for kind in ('connector', 'routsvc', 'recsvc'):
                        self.app.cboxExportType.set(self.app.exportArgLabels[kind])
                        self.app.comboboxExportTypeChanged()
                        self.app.exportFileNameValue.set(kind + '.xml')
                        self.app.exportDataTypeFile()
                        self.assertTrue((self.root / 'exports' / (kind + '.xml')).is_file())
                        self.assertIn('Not schema-validated:', self.app.xmlValidationStatus.get())
                        self.assertIn('Not schema-validated:', self.app.statusText.get())
                    error.assert_not_called()
                    self.app.setXmlTemplateDirectory(str(self.root))
                    self.app.exportFileNameValue.set('missing.xml')
                    self.app.exportDataTypeFile()
                error.assert_called_once()
                self.assertIn('recording_service.xml.txt', error.call_args.args[1])
                self.assertIn('export failed', self.app.statusText.get())
                self.assertFalse((self.root / 'exports/missing.xml').exists())

    def enable_python(self):
        (self.home / 'rti_versions.xml').write_text(
            '<rti><host><base_version>7.7.0.1</base_version></host></rti>')
        self.app.refreshConnextInstallations()
        self.app.cboxExportType.set(rtiddsgen.PYTHON_LABEL)
        self.app.comboboxExportTypeChanged()
        self.app.exportFileNameValue.set('types.idl')

    def test_python_option_parameters_refresh_and_missing_launcher(self):
        self.app.generatorParameters.set('-language Java -d java')
        self.enable_python()
        self.assertEqual(self.app.cboxExportType['values'].count(rtiddsgen.PYTHON_LABEL), 1)
        self.assertEqual(self.app.generatorParameters.get(), rtiddsgen.PYTHON_PARAMETERS)
        self.assertIn('-language Python', self.app.generatorTargetText.get())
        self.app.generatorParameters.set('-create typefiles -d custom-python')
        self.select_generator()
        self.assertEqual(self.app.generatorParameters.get(), '-language Java -d java')
        self.app.cboxExportType.set(rtiddsgen.PYTHON_LABEL)
        self.app.comboboxExportTypeChanged()
        self.assertEqual(self.app.generatorParameters.get(), '-create typefiles -d custom-python')
        self.app.resetGeneratorParameters()
        settings = CfgSettings(self.root).cfgVal
        self.assertEqual(settings['rtiddsgenPythonParameters'], rtiddsgen.PYTHON_PARAMETERS)
        self.assertEqual(settings['rtiddsgenParameters'], '-language Java -d java')
        (self.home / 'bin' / ('rtiddsgen.exe' if os.name == 'nt' else 'rtiddsgen')).unlink()
        self.app.refreshConnextInstallations()
        self.assertIn('disabled', self.app.buttonExpTypeInfo.state())
        self.assertIn(rtiddsgen.PYTHON_LABEL, self.app.cboxExportType['values'])
        (self.home / 'rti_versions.xml').unlink()
        self.app.refreshConnextInstallations()
        self.assertNotIn(rtiddsgen.PYTHON_LABEL, self.app.cboxExportType['values'])
        self.assertEqual(self.app.cboxExportType.get(), self.app.exportArgLabels['idl'])
        self.assertIn('could not be established', self.app.connextStatus.get())

    def test_python_confirmation_and_idl_preview(self):
        self.enable_python()
        with patch('scan_ui.messagebox.askyesno', return_value=False) as confirm:
            self.app.startGeneratorExport(RECORDS, False)
        self.assertIn('-language Python', confirm.call_args.args[1])
        self.assertIn('-platform universal', confirm.call_args.args[1])
        self.assertFalse((self.root / 'exports').exists())
        with patch.object(self.app.typeTree, 'focus', return_value='type-id'):
            self.app.dbFileNames = ['unused']
            self.app.typeTreeRef = {'type-id': ['', '', '', '', '', '0']}
            with patch.object(self.app, 'getTypesFromDatabase', return_value=RECORDS):
                self.app.previewSelectedType()
        self.assertIn('struct Example_', self.app.previewText.get('1.0', 'end'))

    @unittest.skipIf(os.name == 'nt', 'POSIX fake launcher')
    def test_python_without_native_targets_runs_through_gui(self):
        self.enable_python()
        (self.home / 'lib/archA').rmdir()
        self.app.refreshConnextInstallations()
        self.assertEqual(self.app.generatorTargets, {rtiddsgen.PYTHON_LABEL: 'universal'})
        self.assertEqual(self.app.cboxExportType.get(), rtiddsgen.PYTHON_LABEL)
        self.app.exportFileNameValue.set('types.idl')
        with patch.object(self.app, 'getListOfSelectedTypeIds', return_value=[
                ['type-id', 'Example', 'example_msgs', 'unused']]):
            with patch.object(self.app, 'getTypesFromDatabase', return_value=RECORDS):
                with patch('scan_ui.messagebox.askyesno', return_value=True):
                    with patch('scan_ui.messagebox.showerror') as error:
                        self.app.exportDataTypeFile()
                        deadline = time.monotonic() + 10
                        while self.app.generatorRunning and time.monotonic() < deadline:
                            self.app.update()
                            time.sleep(0.01)
        error.assert_not_called()
        self.assertFalse(self.app.generatorRunning)
        self.assertIn('completed', self.app.statusText.get())
        self.assertTrue((self.root / 'exports/universal/types.idl').is_file())
        self.assertTrue((self.root / 'exports/universal/python/invocation.json').is_file())

    @unittest.skipIf(os.name == 'nt', 'POSIX fake launcher')
    def test_failed_generation_restores_controls_and_retains_files(self):
        self.app.generatorParameters.set(rtiddsgen.DEFAULT_PARAMETERS + ' -fail')
        with patch('scan_ui.messagebox.askyesno', return_value=True):
            with patch('scan_ui.messagebox.showerror') as error:
                self.app.startGeneratorExport(RECORDS, True)
                deadline = time.monotonic() + 10
                while self.app.generatorRunning and time.monotonic() < deadline:
                    self.app.update()
                    time.sleep(0.01)
        self.assertFalse(self.app.generatorRunning)
        error.assert_called_once()
        self.assertIn('incomplete', self.app.statusText.get())
        self.assertNotIn('disabled', self.app.generatorEntry.state())
        self.assertTrue((self.root / 'exports/archA/types.idl').is_file())
        self.assertTrue((self.root / 'exports/archA/c++11/invocation.json').is_file())

    @unittest.skipIf(os.name == 'nt', 'POSIX fake launcher')
    def test_async_execution_logs_controls_and_blocked_close(self):
        with patch('scan_ui.messagebox.askyesno', return_value=True) as confirm:
            self.app.startGeneratorExport(RECORDS, False)
        confirm.assert_called_once()
        self.assertTrue(self.app.generatorRunning)
        self.assertIn('disabled', self.app.generatorEntry.state())
        self.assertIn('disabled', self.app.cboxExportType.state())
        with patch('scan_ui.messagebox.showinfo') as info:
            self.app.closeToolkit()
        info.assert_called_once()
        self.app.exportDataTypeFile()
        self.assertIn('already running', self.app.statusText.get())
        ticks = []
        self.app.after(0, lambda: ticks.append(True))
        deadline = time.monotonic() + 10
        while self.app.generatorRunning and time.monotonic() < deadline:
            self.app.update()
            time.sleep(0.01)
        self.assertFalse(self.app.generatorRunning)
        self.assertTrue(ticks)
        self.assertNotIn('disabled', self.app.generatorEntry.state())
        self.assertIn('readonly', self.app.cboxExportType.state())
        self.assertEqual(self.app.exportFileNameValue.get(), 'types.idl')
        self.assertIn('completed', self.app.statusText.get())
        self.assertLessEqual(len(self.app.generatorLog.get('1.0', 'end-1c')), 64000)
        log = next((self.root / 'exports/archA').glob('rtiddsgen-*.log')).read_text()
        self.assertIn('x' * 300000, log)
        self.assertIn('stderr message', log)
        self.assertNotIn('module dds_', (self.root / 'exports/archA/types.idl').read_text())


if __name__ == '__main__':
    unittest.main()
