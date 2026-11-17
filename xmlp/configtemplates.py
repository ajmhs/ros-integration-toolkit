"""Strict, dependency-free templates for service configurations."""

import html
from pathlib import Path
import re
import shutil
import subprocess
import warnings
import xml.etree.ElementTree as ET


TEMPLATE_DIRECTORY = Path(__file__).resolve().parent / 'exports'
SCHEMAS = {
    'connector': 'rti_dds_profiles.xsd',
    'routing_service': 'rti_routing_service.xsd',
    'recording_service': 'rti_recording_service.xsd',
}
_MARKER = re.compile(r'<!--\s*(BEGIN|END)\s+([^<>]+?)\s*-->')
_PLACEHOLDER = re.compile(r'\{\{([^{}]+)\}\}')


def render_template(source, values, types, filename):
    """Expand non-nested TYPES blocks and XML-escaped scalar placeholders."""
    without_placeholders = _PLACEHOLDER.sub('', source)
    if '{{' in without_placeholders or '}}' in without_placeholders:
        raise ValueError('{}: malformed placeholder; use {{{{NAME}}}}'.format(filename))

    def substitute(text, context):
        def replace(match):
            name = match[1]
            if name not in context:
                raise ValueError('{}: unknown placeholder {{{{{}}}}}'.format(filename, name))
            return context[name]
        return _PLACEHOLDER.sub(replace, text)

    output = []
    position = 0
    block_start = None
    for match in _MARKER.finditer(source):
        action, name = match.groups()
        if name != 'TYPES':
            raise ValueError('{}: unknown repeat block {}'.format(filename, name))
        if action == 'BEGIN':
            if block_start is not None:
                raise ValueError('{}: nested repeat blocks are not supported'.format(filename))
            output.append(substitute(source[position:match.start()], values))
            block_start = match.end()
        else:
            if block_start is None:
                raise ValueError('{}: END TYPES without BEGIN TYPES'.format(filename))
            block = source[block_start:match.start()]
            # Validate placeholders even when the selection is empty.
            substitute(block, dict(values, INDEX='', TYPE_NAME='', TYPE_REF=''))
            for item in types:
                output.append(substitute(block, dict(values, **item)))
            block_start = None
            position = match.end()
    if block_start is not None:
        raise ValueError('{}: BEGIN TYPES without END TYPES'.format(filename))
    output.append(substitute(source[position:], values))
    return ''.join(output)


def render_configuration(kind, type_definitions, selected_types,
                         template_directory=None, connext_home=None):
    directory = Path(template_directory) if template_directory else TEMPLATE_DIRECTORY
    filename = directory / (kind + '.xml.txt')
    schema = Path(connext_home) / 'resource/schema' / SCHEMAS[kind] if connext_home else None
    schema_location = (schema.resolve().as_uri() if schema and schema.is_file() else
                       'http://community.rti.com/schema/6.1.0/' + SCHEMAS[kind])
    values = {
        'TYPE_DEFINITIONS': type_definitions,
        'SCHEMA_LOCATION': html.escape(schema_location, quote=True),
    }
    types = [
        {name: html.escape(str(value), quote=True) for name, value in item.items()}
        for item in selected_types
    ]
    try:
        source = filename.read_text(encoding='utf-8')
    except UnicodeError as exc:
        raise ValueError('{}: template must be UTF-8: {}'.format(filename, exc)) from exc
    rendered = render_template(source, values, types, filename)
    try:
        root = ET.fromstring(rendered)
    except ET.ParseError as exc:
        raise ValueError('{}: generated XML is not well formed: {}'.format(filename, exc)) from exc
    if root.tag != 'dds':
        raise ValueError('{}: expected a <dds> root element'.format(filename))
    if kind != 'connector' and root.find(kind) is None:
        raise ValueError('{}: missing <{}> configuration'.format(filename, kind))
    if kind == 'connector':
        _check_connector_names(root, selected_types, filename)
    validator = shutil.which('xmllint')
    if not schema or not schema.is_file():
        validation = 'Not schema-validated: no local {} in the selected Connext installation'.format(SCHEMAS[kind])
    elif not validator:
        validation = 'Not schema-validated: xmllint is not available (local schema: {})'.format(schema)
    else:
        result = subprocess.run(
            [validator, '--nonet', '--noout', '--schema', str(schema.resolve()), '-'],
            input=rendered, text=True, encoding='utf-8', capture_output=True,
        )
        if result.returncode:
            raise ValueError('{}: schema validation failed against {}:\n{}'.format(
                filename, schema, result.stderr.strip() or result.stdout.strip()))
        validation = 'Schema-validated against {}'.format(schema)
    return rendered, validation


def _check_connector_names(root, selected_types, filename):
    library = root.find("./domain_participant_library[@name='MyParticipantLibrary']")
    participant = library.find("./domain_participant[@name='MyDPart']") if library is not None else None
    if participant is None:
        raise ValueError('{}: Connector example requires MyParticipantLibrary::MyDPart'.format(filename))
    for item in selected_types:
        name = item['TYPE_NAME']
        publishers = [node for node in participant.findall('publisher')
                      if node.get('name') == 'dds{}Pub'.format(name)]
        if not any(writer.get('name') == 'dds{}Writer'.format(name)
                   for publisher in publishers for writer in publisher.findall('data_writer')):
            raise ValueError('{}: Connector example requires dds{}Pub::dds{}Writer'.format(filename, name, name))


def report_validation(message, callback):
    if callback:
        callback(message)
    elif message.startswith('Not schema-validated:'):
        warnings.warn(message, UserWarning, stacklevel=3)
