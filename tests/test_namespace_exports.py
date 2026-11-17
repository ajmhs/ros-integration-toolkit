import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from idlp import idltypex
from scan_ui import TypeRepoUI
from xmlp import xmltypex


class NamespaceExportTests(unittest.TestCase):
    def setUp(self):
        self.records = [
            [
                ('child-id', 'Child', 'example_msgs', 'msg', '', '[]', '[]', ''),
            ],
            [
                ('parent-id', 'Parent', 'example_msgs', 'msg', '', '[]', '[]', ''),
                [('scalar-id', 'child', 'Child', 'example_msgs', '',
                  'child-id', '', '', '', '')],
                [('array-id', 'children', 'Child', 'example_msgs', '{"0": "a2"}',
                  'child-id', '', '', '', '')],
                [('sequence-id', 'items', 'Child', 'example_msgs', '{"0": "q-1"}',
                  'child-id', '', '', '', '')],
            ],
        ]
        self.selected = [['parent-id', 'Parent', 'example_msgs', 'unused.db']]
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output_path = Path(directory.name)

    def test_type_definitions_and_member_references_use_same_namespace(self):
        for exporter in (idltypex.export_idl_type, xmltypex.export_xml_type):
            for enabled in (False, True):
                with self.subTest(exporter=exporter.__name__, enabled=enabled):
                    output = '\n'.join(exporter(self.records, ddsNamespace=enabled))
                    qualified = 'example_msgs::msg::{}Child_'.format(
                        'dds_::' if enabled else ''
                    )
                    self.assertEqual(output.count(qualified), 3)
                    self.assertEqual('dds_' in output, enabled)

    def test_gui_idl_export_honors_checkbox_for_modules_and_references(self):
        for strip_namespace in (False, True):
            with self.subTest(strip_namespace=strip_namespace):
                ui = SimpleNamespace(
                    generatorRunning=False,
                    generatorTargets={},
                    getListOfSelectedTypeIds=Mock(return_value=self.selected),
                    getTypesFromDatabase=Mock(return_value=self.records),
                    exportStripDDSNSVar=Mock(get=Mock(return_value=strip_namespace)),
                    exportPathValue=Mock(get=Mock(return_value=str(self.output_path))),
                    exportFileNameValue=Mock(get=Mock(return_value='types.idl')),
                    cboxExportType=Mock(get=Mock(return_value='IDL')),
                    exportArgLabels={'idl': 'IDL'},
                    statusText=Mock(),
                )
                TypeRepoUI.exportDataTypeFile(ui)
                output = (self.output_path / 'types.idl').read_text()
                self.assertEqual('module dds_' in output, not strip_namespace)
                qualified = 'example_msgs::msg::{}Child_'.format(
                    '' if strip_namespace else 'dds_::'
                )
                self.assertEqual(output.count(qualified), 3)
                self.assertEqual('dds_' in output, not strip_namespace)

    def test_xml_configuration_references_match_namespace_option(self):
        exporters = (
            xmltypex.export_xml_connector_cfg_file,
            xmltypex.export_xml_routsvc_cfg_file,
            xmltypex.export_xml_recsvc_cfg_file,
            xmltypex.export_xml_webintsvc_cfg_file,
            xmltypex.export_xml_prototyper_cfg_file,
        )
        for exporter in exporters:
            for enabled in (False, True):
                with self.subTest(exporter=exporter.__name__, enabled=enabled):
                    filename = exporter(
                        self.records, str(self.output_path / 'types.xml'),
                        self.selected, ddsNamespace=enabled,
                    )
                    output = Path(filename).read_text()
                    qualified = 'example_msgs::msg::{}Parent_'.format(
                        'dds_::' if enabled else ''
                    )
                    self.assertIn(qualified, output)
                    self.assertEqual('name="dds_"' in output, enabled)
                    self.assertEqual('::dds_::' in output, enabled)

    def test_gui_previews_preserve_formats_dependencies_and_namespaces(self):
        labels = {'idl': 'IDL', 'xml': 'XML', 'connector': 'Connector',
                  'routsvc': 'Routing', 'recsvc': 'Recording'}
        for label in list(labels.values()) + ['IDL + RTIDDSGen']:
            for strip_namespace in (False, True):
                with self.subTest(format=label, strip_namespace=strip_namespace):
                    ui = SimpleNamespace(
                        typeTree=Mock(focus=Mock(return_value='parent-id')),
                        dbFileNames=['unused.db'],
                        typeTreeRef={'parent-id': ['', '', '', '', '', '0']},
                        getTypesFromDatabase=Mock(return_value=self.records),
                        exportStripDDSNSVar=Mock(get=Mock(return_value=strip_namespace)),
                        cboxExportType=Mock(get=Mock(return_value=label)),
                        exportArgLabels=labels,
                        generatorTargets={'IDL + RTIDDSGen': 'arch'},
                        previewText=Mock(),
                    )
                    TypeRepoUI.previewSelectedType(ui)
                    output = ui.previewText.insert.call_args.args[1]
                    is_idl = label in ('IDL', 'IDL + RTIDDSGen')
                    self.assertIn('struct Parent_' if is_idl else '<struct name="Parent_"', output)
                    qualified = 'example_msgs::msg::{}Child_'.format(
                        '' if strip_namespace else 'dds_::')
                    self.assertEqual(output.count(qualified), 3)
                    self.assertEqual('dds_' in output, not strip_namespace)
                    ui.getTypesFromDatabase.assert_called_once_with('parent-id', 'unused.db')


if __name__ == '__main__':
    unittest.main()
