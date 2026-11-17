import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from xmlp import configtemplates, xmltypex


EXPORTERS = {
    'connector': xmltypex.export_xml_connector_cfg_file,
    'routing_service': xmltypex.export_xml_routsvc_cfg_file,
    'recording_service': xmltypex.export_xml_recsvc_cfg_file,
}


class XmlTemplateTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.templates = self.root / 'templates'
        self.templates.mkdir()
        for kind in EXPORTERS:
            shutil.copyfile(configtemplates.TEMPLATE_DIRECTORY / (kind + '.xml.txt'),
                            self.templates / (kind + '.xml.txt'))
        self.records = [
            [(name, name, 'example_msgs', 'msg', '', '[]', '[]', ''),
             [(name + '-member', 'value', 'int32', '', '', '2', '', '', '', '')]]
            for name in ('First', 'Second')
        ]
        self.selected = [[name, name, 'example_msgs', 'unused'] for name in ('First', 'Second')]

    def export(self, kind, **kwargs):
        messages = []
        filename = EXPORTERS[kind](
            self.records, str(self.root / (kind + '.xml')), self.selected,
            reportValidation=messages.append, **kwargs)
        return Path(filename), messages

    def test_multiple_types_namespaces_and_connector_companion(self):
        for kind in EXPORTERS:
            for enabled in (False, True):
                with self.subTest(kind=kind, namespace=enabled):
                    filename, messages = self.export(kind, ddsNamespace=enabled)
                    self.assertIn('Not schema-validated:', messages[0])
                    document = ET.parse(filename).getroot()
                    references = [
                        'example_msgs::msg::{}{}_'.format('dds_::' if enabled else '', name)
                        for name in ('First', 'Second')
                    ]
                    self.assertEqual('name="dds_"' in filename.read_text(), enabled)
                    if kind == 'routing_service':
                        participants = document.findall('.//domain_route/participant')
                        for participant in participants:
                            self.assertEqual([node.get('type_ref') for node in participant.findall('register_type')], references)
                        routes = document.findall('.//topic_route')
                        self.assertEqual(len(routes), 2)
                        for index, route in enumerate(routes):
                            self.assertEqual(route.find('input').get('participant'), '1')
                            self.assertEqual(route.find('output').get('participant'), '2')
                            for direction in ('input', 'output'):
                                self.assertEqual(route.findtext(direction + '/registered_type_name'), references[index])
                                self.assertEqual(route.findtext(direction + '/topic_name'), 'rt/topic_{}'.format(index))
                    elif kind == 'recording_service':
                        self.assertEqual([node.get('type_ref') for node in document.findall('.//domain_participant/register_type')], references)
                        session = document.find('.//session')
                        self.assertEqual(session.get('name'), 'Session')
                        self.assertEqual([node.text for node in session.findall('topic/registered_type_name')], references)
                    else:
                        self.assertEqual([node.get('type_ref') for node in document.findall('.//register_type')], references)
                        source = filename.with_name(filename.stem + '_app.py').read_text()
                        compile(source, str(filename), 'exec')
                        self.assertIn('MyParticipantLibrary::MyDPart', source)
                        for name in ('First', 'Second'):
                            self.assertIn('dds{0}Pub::dds{0}Writer'.format(name), source)
                        self.assertNotIn('<%$', source)

    def test_custom_whole_document_repeats_and_escaped_values(self):
        template = self.templates / 'recording_service.xml.txt'
        source = template.read_text().replace('MyRecordingService', 'CustomRecorder')
        source = source.replace('<domain_id>0</domain_id>', '<domain_id>42</domain_id>')
        source = source.replace('<topic name="rt/topic_{{INDEX}}">', '<topic name="custom/{{TYPE_NAME}}">')
        template.write_text(source)
        filename, _ = self.export('recording_service', templateDirectory=self.templates)
        document = ET.parse(filename).getroot()
        self.assertEqual(document.find('recording_service').get('name'), 'CustomRecorder')
        self.assertEqual(document.findtext('.//domain_id'), '42')
        self.assertEqual([node.get('name') for node in document.findall('.//session/topic')],
                         ['custom/First', 'custom/Second'])
        rendered, _ = configtemplates.render_configuration(
            'recording_service', '<types/>',
            [{'INDEX': 0, 'TYPE_NAME': 'A&"B', 'TYPE_REF': 'pkg::A&"B'}], self.templates)
        document = ET.fromstring(rendered)
        self.assertEqual(document.find('.//topic').get('name'), 'custom/A&"B')
        self.assertEqual(document.findtext('.//registered_type_name'), 'pkg::A&"B')

    def test_invalid_custom_templates_do_not_overwrite_or_fall_back(self):
        template = self.templates / 'routing_service.xml.txt'
        original = template.read_text()
        output = self.root / 'routing_service.xml'
        output.write_text('keep original')
        cases = [
            ('', 'not well formed'),
            ('<notdds/>', 'expected a <dds>'),
            ('<dds/>', 'missing <routing_service>'),
            (original.replace('{{INDEX}}', '{{TYPO}}'), 'unknown placeholder'),
            (original.replace('{{INDEX}}', '{{INDEX}'), 'malformed placeholder'),
            (original.replace('<!-- END TYPES -->', '', 1), 'nested repeat'),
            (original + '<!-- END TYPES -->', 'without BEGIN'),
            (original + '<!-- BEGIN TYPES -->', 'without END'),
            (original.replace('BEGIN TYPES', 'BEGIN WRONG'), 'unknown repeat'),
        ]
        for source, error in cases:
            with self.subTest(error=error):
                template.write_text(source)
                with self.assertRaisesRegex(ValueError, error) as caught:
                    self.export('routing_service', templateDirectory=self.templates)
                self.assertIn(str(template), str(caught.exception))
                self.assertEqual(output.read_text(), 'keep original')
        template.unlink()
        with self.assertRaises(FileNotFoundError):
            self.export('routing_service', templateDirectory=self.templates)
        self.assertEqual(output.read_text(), 'keep original')

    def test_connector_names_must_match_companion(self):
        template = self.templates / 'connector.xml.txt'
        for old in ('MyDPart', 'dds{{TYPE_NAME}}Writer'):
            original = (configtemplates.TEMPLATE_DIRECTORY / template.name).read_text()
            template.write_text(original.replace(old, 'Different'))
            with self.assertRaisesRegex(ValueError, 'Connector example requires'):
                self.export('connector', templateDirectory=self.templates)
        self.assertFalse((self.root / 'connector.xml').exists())

    def test_bundled_templates_and_companion_are_independent_of_cwd(self):
        previous = Path.cwd()
        try:
            os.chdir(self.root)
            filename, _ = self.export('connector')
        finally:
            os.chdir(previous)
        self.assertTrue(filename.is_file())
        self.assertTrue(filename.with_name(filename.stem + '_app.py').is_file())

    def test_validation_unavailable_and_failure_are_explicit(self):
        home = self.root / 'Connext'
        schema = home / 'resource/schema/rti_routing_service.xsd'
        schema.parent.mkdir(parents=True)
        schema.write_text('placeholder for mocked validator')
        with patch('xmlp.configtemplates.shutil.which', return_value=None):
            _, messages = self.export('routing_service', connextHome=home)
        self.assertIn('Not schema-validated: xmllint', messages[0])
        output = self.root / 'routing_service.xml'
        output.write_text('keep original')
        with patch('xmlp.configtemplates.shutil.which', return_value='/tools/xmllint'):
            with patch('xmlp.configtemplates.subprocess.run', return_value=subprocess.CompletedProcess(
                    [], 1, '', 'invalid service configuration')) as run:
                with self.assertRaisesRegex(ValueError, 'schema validation failed'):
                    self.export('routing_service', connextHome=home)
        self.assertIn('--nonet', run.call_args.args[0])
        self.assertEqual(output.read_text(), 'keep original')
        with self.assertWarnsRegex(UserWarning, 'Not schema-validated'):
            xmltypex.export_xml_recsvc_cfg_file(
                self.records, str(self.root / 'warning.xml'), self.selected)

    def test_installed_schemas_for_both_namespaces(self):
        home = Path(os.environ.get('NDDSHOME', ''))
        if not (home / 'resource/schema/rti_recording_service.xsd').is_file() or not shutil.which('xmllint'):
            self.skipTest('Connext service schemas and xmllint are required')
        for kind in EXPORTERS:
            for enabled in (False, True):
                with self.subTest(kind=kind, namespace=enabled):
                    _, messages = self.export(kind, connextHome=home, ddsNamespace=enabled)
                    self.assertTrue(messages[0].startswith('Schema-validated against'))


if __name__ == '__main__':
    unittest.main()
