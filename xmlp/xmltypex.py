#
# (c) 2022 Copyright, Real-Time Innovations.  All rights reserved.
# No duplications, whole or partial, manual or electronic, may be made
# without express written permission.  Any such copies, or revisions thereof,
# must display this notice unaltered.
# This code contains trade secrets of Real-Time Innovations, Inc.
#
# xmltypex.py -- export XML data type info from database record list
import json
from sqldb import types as idltypes
from pathlib import Path
from . import configtemplates

# export (print) a single XML file of the passed-in type collection
def export_xml_type(trec, ddsNamespace=True):
    xmlout = []
    xmlout.append('<types>')
    for item in trec:
        # xmlout = []
        typedefLines = []
        ind = 2
        indstep = 2
        modpath = item[0][2].split('/')     # typePath
        midx = 0
        for mod in modpath:
            xmlout.append('{}<module name="{}">'.format(' ' * ind, modpath[midx]))
            ind += indstep
            midx += 1
        modkind = item[0][3]
        if 'msg' in modkind:
            modkind = 'msg'
        elif 'srv' in modkind:
            modkind = 'srv'
        elif 'act' in modkind:
            modkind = 'action'
        xmlout.append('{}<module name="{}">'.format(' ' * ind, modkind))
        ind += indstep
        # Optionally emit a `dds_` nested module. This isn't mandatory now
        # thanks to the ros2 aliasing improvements in Connext 7.5.0 
        if ddsNamespace:
            xmlout.append('{}<module name="dds_">'.format(' ' * ind))
            ind += indstep

        if '-const' in item[0][3]:          # typeKind
            xmlout.append('{}<module name="{}">'.format(' ' * ind, item[0][1]))
        elif item[0][1].endswith('_'):
            xmlout.append('{}<struct name="{}">'.format(' ' * ind, item[0][1]))
        else:
            xmlout.append('{}<struct name="{}_">'.format(' ' * ind, item[0][1]))
        ind += indstep

        # insert new xml output code (from IDL out) ----------------------------------------------------------
        # output the members
        for elem in item[1:]:
            eTypeName = elem[0][2]
            eTypePath = elem[0][3]

            # if the idkeyRef shows it's a primitive value, convert to XML primitive typename
            if len(eTypePath) > 0:
                # Qualify referenced type names with their module path. When
                # `ddsNamespace` is enabled we include the `dds_` namespace
                # segment in the qualification.
                if ddsNamespace:
                    eTypeName = '{}::{}::dds_::{}_'.format(eTypePath, modkind, eTypeName)
                else:
                    eTypeName = '{}::{}::{}_'.format(eTypePath, modkind, eTypeName)
            isBasicType = len(elem[0][5]) < 3
            if isBasicType:
                eTypeName = idltypes.typeNumberToTypeName(int(elem[0][5]), 'xml')

            if elem[0][9]: # comments
                xmlout.append('{}<!-- {} -->'.format(' ' * ind, elem[0][9]))

            # extract any const or default values
            valdefs = ''
            if elem[0][6] != '':        # valdefs
                try:
                    valdefs = json.loads(elem[0][6])
                except:
                    print('formatting error for valdefs with: {}'.format(elem[0]))
                    break
            isConst = 'const' in valdefs

            # start the line
            xmlOutLine = '{}'.format(' ' * ind)

            # const or member?
            if isConst:
                xmlOutLine += '<const '
            else:
                xmlOutLine += '<member '

            # if sequence, specify max length here

            # member name
            xmlOutLine += 'name="{}" '.format(elem[0][1])

            # get any attributes that show use/length of array, sequence, string
            dbAttrib = {}
            if elem[0][4] == '':
                if isConst:
                    if eTypeName == 'boolean' and (valdefs['const'] == 'TRUE' or valdefs['const'] == 'FALSE'):
                        valdefs['const'] = valdefs['const'].lower()
                    xmlOutLine += 'type="{}" value="{}"/>'.format(eTypeName, valdefs['const'])
                else:
                    if isBasicType:
                        xmlOutLine += 'type="{}"/>'.format(eTypeName)
                    else:
                        xmlOutLine += 'type="nonBasic" nonBasicTypeName="{}"/>'.format(eTypeName)
            else:
                dbAttrib = json.loads(elem[0][4])
                if len(dbAttrib) == 1:
                    # 1 attrib == string, sequence, or array
                    if dbAttrib['0'][0] == 's':
                        # string
                        xmlOutLine += 'stringMaxLength="{}" type="{}"/>'.format(dbAttrib['0'][1:], eTypeName)
                    elif dbAttrib['0'][0] == 'q':
                        # sequence
                        if isBasicType:
                            xmlOutLine += 'sequenceMaxLength="{}" type="{}"/>'.format(dbAttrib['0'][1:], eTypeName)
                        else:
                            xmlOutLine += 'sequenceMaxLength="{}" type="nonBasic" nonBasicTypeName="{}"/>'.format(dbAttrib['0'][1:], eTypeName)
                    elif dbAttrib['0'][0] == 'a':
                        # array
                        if isBasicType:
                            xmlOutLine += 'type="{}" arrayDimensions="{}"/>'.format(eTypeName, dbAttrib['0'][1:])
                        else:
                            # FIXME: not certain if you can have arrays of nonbasic types.
                            xmlOutLine += 'type="nonBasic" nonBasicTypeName="{}" arrayDimensions="{}"/>'.format(eTypeName, dbAttrib['0'][1:])
                    else:
                        print('!!!!!!!!!!!!!!!!! Unknown attrib[0]: {}'.format(elem[0]))

                elif len(dbAttrib) == 2:
                    if dbAttrib['0'][0] == 'q':
                        if dbAttrib['1'][0] == 's':
                            # sequence of strings
                            xmlOutLine += 'sequenceMaxLength="{}" stringMaxLength="{}" type="{}"/>'.format(dbAttrib['0'][1:], dbAttrib['1'][1:], eTypeName)
                        elif dbAttrib['1'][0] == 'q':
                            # sequence of sequences of non-string type (NEEDS TYPEDEF)
                            typedefName = '{}__{}'.format(eTypeName, dbAttrib['1'][1:])
                            typedefLines.append('<typedef name="{}" type="{}" sequenceMaxLength="{}"/>'.format(typedefName, eTypeName, dbAttrib['1'][1:]))
                            xmlOutLine += 'type="nonBasic" nonBasicTypeName="{}" sequenceMaxLength="{}"/>'.format(eTypeName, dbAttrib['0'][1:])
                        elif dbAttrib['1'][0] == 'a':
                            # sequence of arrays of non-string type (NEEDS TYPEDEF)
                            typedefName = '{}__{}'.format(eTypeName, dbAttrib['1'][1:])
                            typedefLines.append('<typedef name="{}" type="{}" dimensions="{}"/>'.format(typedefName, eTypeName, dbAttrib['1'][1:]))
                            xmlOutLine += 'type="nonBasic" nonBasicTypeName="{}" sequenceMaxLength="{}"/>'.format(eTypeName, dbAttrib['0'][1:])
                        else:
                            print('!!!!!!!!!!!!Unknown attrib[0]: {}'.format(elem[0]))

                    elif dbAttrib['0'][0] == 'a':
                        if dbAttrib['1'][0] == 'q':
                            # array of sequences of non-string type
                            if isBasicType:
                                xmlOutLine += 'type="{}", arrayDimensions="{}" sequenceMaxLength="{}"/>'.format(eTypeName, dbAttrib['0'][1:], dbAttrib['1'][1:])
                            else:
                                xmlOutLine += 'type="nonBasic" nonBasicTypeName="{}" arrayDimensions="{}" sequenceMaxLength="{}"/>'.format(eTypeName, dbAttrib['0'][1:], dbAttrib['1'][1:])
                        else:
                            print('Unknown|unsupported attrib[0]: {}'.format(elem[0]))
                    else:
                        print('!!!!!!!!!!!! Unknown attrib[0]: {}'.format(elem[0]))

                elif len(dbAttrib) == 3:
                    if dbAttrib['0'][0] == 'q' and dbAttrib['1'][0] == 'q' and dbAttrib['2'][0] == 's':
                        # sequence of sequence of strings (needs TYPEDEF)  not sure if this is allowed
                        typedefName = '{}__{}'.format(eTypeName, dbAttrib['1'][1:])
                        typedefLines.append('<typedef name="{}" stringMaxLength="{}" type="{}" sequenceMaxLength="{}"/>'.format(typedefName, dbAttrib['2'][1:], eTypeName, dbAttrib['1'][1:]))
                        xmlOutLine += 'type="nonBasic" nonBasicTypeName="{}" sequenceMaxLength="{}"/>'.format(eTypeName, dbAttrib['0'][1:])
                    else:
                        print('!!!!!!!!!!!!!! Unknown attrib[0]: {}'.format(elem[0]))
                else:
                    print('!!!!!!!!!!!! Unknown attrib: {}'.format(elem[0]))

            xmlout.append(xmlOutLine)

        ind -= indstep
        if '-const' in item[0][3]:
            xmlout.append('{}</module>'.format(' ' * ind))
        else:
            xmlout.append('{}</struct>'.format(' ' * ind))
        ind -= indstep
        while ind >= 2:
            xmlout.append('{}</module>'.format(' ' * ind))
            ind -= indstep

    xmlout.append('</types>')
    return xmlout
  
# file exporters
def _qualified_msg_type_name(typeName, typePath, ddsNamespace):
    return '{}::msg::{}{}_'.format(typePath, 'dds_::' if ddsNamespace else '', typeName)


# XML data type definitions file -----------------------------------------------------
def export_xml_type_file(trec, typeFileName, typeNameList=[], ddsNamespace=True):
    # wrap the types in header and footer
    xmlTypeFile = []
    xmlTypeFile.append('<?xml version="1.0" encoding="UTF-8"?>')
    xmlTypeFile.append('<dds xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:noNamespaceSchemaLocation="http://community.rti.com/schema/6.1.0/rti_dds_topic_types.xsd">')
    xmlTypeFile.extend(export_xml_type(trec, ddsNamespace))
    xmlTypeFile.append('</dds>')

    # write to file
    if not typeFileName.endswith('.xml'):
        typeFileName = typeFileName + '.xml'
    f = open(typeFileName, "w")
    for line in xmlTypeFile:
        f.write(line + '\n')
    f.close()
    return str(typeFileName)



def _render_service_configuration(kind, trec, typeNameList, ddsNamespace,
                                  templateDirectory, connextHome):
    if not typeNameList:
        raise ValueError('Select at least one type for the service configuration')
    selected = [
        {'INDEX': index, 'TYPE_NAME': item[1],
         'TYPE_REF': _qualified_msg_type_name(item[1], item[2], ddsNamespace)}
        for index, item in enumerate(typeNameList)
    ]
    return configtemplates.render_configuration(
        kind, '\n'.join(export_xml_type(trec, ddsNamespace)), selected,
        templateDirectory, connextHome,
    )


def _write_service_configuration(typeFileName, rendered, validation, reportValidation):
    filename = typeFileName if typeFileName.endswith('.xml') else typeFileName + '.xml'
    Path(filename).write_text(rendered, encoding='utf-8')
    configtemplates.report_validation(validation, reportValidation)
    return filename


# RTI Connector XML config file ----------------------------------------------------------
def export_xml_connector_cfg_file(trec, typeFileName, typeNameList, ddsNamespace=True,
                                  *, templateDirectory=None, connextHome=None,
                                  reportValidation=None):
    rendered, validation = _render_service_configuration(
        'connector', trec, typeNameList, ddsNamespace, templateDirectory, connextHome)
    filename = typeFileName if typeFileName.endswith('.xml') else typeFileName + '.xml'
    source = (configtemplates.TEMPLATE_DIRECTORY / 'connector_pub.py.txt').read_text(encoding='utf-8')
    writers = '\n'.join(
        '    {0}_Writer = connector.get_output("dds{0}Pub::dds{0}Writer")'.format(item[1])
        for item in typeNameList)
    writes = '\n'.join('        {}_Writer.write()'.format(item[1]) for item in typeNameList)
    source = source.replace('"/<%$<GroupXMLFileName>$%>"', json.dumps('/' + Path(filename).name))
    source = source.replace('<%$<ListPubWriters>$%>', writers)
    source = source.replace('<%$<ListWriteOps>$%>', writes)
    Path(filename).write_text(rendered, encoding='utf-8')
    Path(filename).with_name(Path(filename).stem + '_app.py').write_text(source, encoding='utf-8')
    configtemplates.report_validation(validation, reportValidation)
    return filename

# RTI Routing Service XML config file ----------------------------------------------------------
def export_xml_routsvc_cfg_file(trec, typeFileName, typeNameList, ddsNamespace=True,
                                *, templateDirectory=None, connextHome=None,
                                reportValidation=None):
    rendered, validation = _render_service_configuration(
        'routing_service', trec, typeNameList, ddsNamespace, templateDirectory, connextHome)
    return _write_service_configuration(typeFileName, rendered, validation, reportValidation)

# RTI Recording Service XML config file ----------------------------------------------------------
def export_xml_recsvc_cfg_file(trec, typeFileName, typeNameList, ddsNamespace=True,
                               *, templateDirectory=None, connextHome=None,
                               reportValidation=None):
    rendered, validation = _render_service_configuration(
        'recording_service', trec, typeNameList, ddsNamespace, templateDirectory, connextHome)
    return _write_service_configuration(typeFileName, rendered, validation, reportValidation)

# RTI Web Integration Service XML config file ----------------------------------------------------------
def export_xml_webintsvc_cfg_file(trec, typeFileName, typeNameList, ddsNamespace=True):
    # wrap the types in header and footer
    configFile = []
    configFile.append('<?xml version="1.0" encoding="UTF-8"?>')
    configFile.append('<dds xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"')
    configFile.append('     xsi:noNamespaceSchemaLocation="http://community.rti.com/schema/6.1.0/rti_web_integration_service.xsd">')
    # data type info 
    configFile.extend(export_xml_type(trec, ddsNamespace))
    # QoS library
    configFile.append('  <qos_library name="QosLibrary">')
    configFile.append('    <qos_profile name="DefaultProfile" base_name="BuiltinQosLibExp::Generic.BestEffort" is_default_qos="true">')
    configFile.append('      <participant_qos>')
    configFile.append('        <transport_builtin>')
    configFile.append('          <mask>UDPV4 | SHMEM</mask>')
    configFile.append('        </transport_builtin>')
    configFile.append('      </participant_qos>')
    configFile.append('    </qos_profile>')
    configFile.append('  </qos_library>')
    # domain
    configFile.append('  <domain_library name="WebIntSvcDomainLibrary">')
    configFile.append('    <domain name="WebIntDomain" domain_id="0">')
    for idx, tTmp in enumerate(typeNameList):
        typeRef = _qualified_msg_type_name(tTmp[1], tTmp[2], ddsNamespace)
        configFile.append('      <register_type name="{}" type_ref="{}" />'.format(typeRef, typeRef))
        configFile.append('      <topic name="topic_{}" register_type_ref="{}" />'.format(idx, typeRef))
    configFile.append('    </domain>')
    configFile.append('  </domain_library>')
    # web integration service
    configFile.append('  <web_integration_service name="webIntExample">')
    configFile.append('    <application name="exampleApp">')
    configFile.append('      <domain_participant name="MyParticipant"')
    configFile.append('            domain_ref="WebIntSvcDomainLibrary::WebIntDomain" >')
    configFile.append('        <publisher name="MyPublisher">')
    for idx, tTmp in enumerate(typeNameList):
        configFile.append('          <data_writer name="My{}Writer" topic_ref="topic_{}" />'.format(tTmp[1], idx))
    configFile.append('        </publisher>')
    configFile.append('        <subscriber name="MySubscriber">')
    for idx, tTmp in enumerate(typeNameList):
        configFile.append('          <data_reader name="My{}Reader" topic_ref="topic_{}" />'.format(tTmp[1], idx))
    configFile.append('        </subscriber>')
    configFile.append('        <participant_qos base_name="QosLibrary::DefaultProfile" />')
    configFile.append('      </domain_participant>')
    configFile.append('    </application>')
    configFile.append('  </web_integration_service>')
    configFile.append('</dds>')

    # write to file
    if not typeFileName.endswith('.xml'):
        typeFileName = typeFileName + '.xml'
    f = open(typeFileName, "w")
    for line in configFile:
        f.write(line + '\n')
    f.close()
    return typeFileName

# RTI Prototyper XML config file ----------------------------------------------------------
def export_xml_prototyper_cfg_file(trec, typeFileName, typeNameList, ddsNamespace=True):
    # wrap the types in header and footer
    configFile = []
    configFile.append('<?xml version="1.0" encoding="UTF-8"?>')
    configFile.append('<dds xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"')
    configFile.append('     xsi:noNamespaceSchemaLocation="http://community.rti.com/schema/6.1.0/rti_dds_profiles.xsd">')
    # QoS library
    configFile.append('  <qos_libraryname="qosLibrary">')
    configFile.append('    <qos_profilename="TransientDurability" is_default_qos="true">')
    configFile.append('      <datawriter_qos>')
    configFile.append('        <durability>')
    configFile.append('          <kind>TRANSIENT_LOCAL_DURABILITY_QOS</kind>')
    configFile.append('        </durability>')
    configFile.append('        <reliability>')
    configFile.append('          <kind>RELIABLE_RELIABILITY_QOS</kind>')
    configFile.append('        </reliability>')
    configFile.append('        <history>')
    configFile.append('          <kind>KEEP_LAST_HISTORY_QOS</kind>')
    configFile.append('          <depth>20</depth>')
    configFile.append('        </history>')
    configFile.append('      </datawriter_qos>')
    configFile.append('      <datareader_qos>')
    configFile.append('        <durability>')
    configFile.append('          <kind>TRANSIENT_LOCAL_DURABILITY_QOS</kind>')
    configFile.append('        </durability>')
    configFile.append('        <reliability>')
    configFile.append('          <kind>RELIABLE_RELIABILITY_QOS</kind>')
    configFile.append('        </reliability>')
    configFile.append('        <history>')
    configFile.append('          <kind>KEEP_LAST_HISTORY_QOS</kind>')
    configFile.append('          <depth>10</depth>')
    configFile.append('        </history>')
    configFile.append('      </datareader_qos>')
    configFile.append('    </qos_profile>')
    configFile.append('  </qos_library>')
    # data type info 
    configFile.extend(export_xml_type(trec, ddsNamespace))
    # domain
    configFile.append('  <domain_library name="MyDomainLibrary">')
    configFile.append('    <domain name="MyProtoDomain" domain_id="0">')
    for idx, tTmp in enumerate(typeNameList):
        typeRef = _qualified_msg_type_name(tTmp[1], tTmp[2], ddsNamespace)
        configFile.append('      <register_type name="{}" kind="dynamicData" type_ref="{}" />'.format(typeRef, typeRef))
        configFile.append('      <topic name="topic_{}" register_type_ref="{}"/>'.format(idx, typeRef))
    configFile.append('    </domain>')
    configFile.append('  </domain_library>')
    # participant
    configFile.append('  <participant_library name="MyParticipantLibrary">')
    configFile.append('    <domain_participant name="PublicationParticipant" domain_ref="MyDomainLibrary::MyProtoDomain">')
    configFile.append('      <publisher name="MyPublisher">')
    for idx, tTmp in enumerate(typeNameList):
        configFile.append('        <data_writer name="{}Writer" topic_ref="topic_{}">'.format(tTmp[1], idx))
        configFile.append('          <datawriter_qos name="{}_writer_qos" base_name="qosLibrary::TransientDurability"/>'.format(tTmp[1]))
        configFile.append('        </data_writer>')
    configFile.append('      </publisher>')
    configFile.append('    </domain_participant>')
    configFile.append('    <domain_participant name="SubscriptionParticipant" domain_ref="MyDomainLibrary::MyProtoDomain">')
    configFile.append('      <subscriber name="MySubscriber">')
    for idx, tTmp in enumerate(typeNameList):
        configFile.append('        <data_reader name="{}Reader" topic_ref="topic_{}">'.format(tTmp[1], idx))
        configFile.append('          <datareader_qos name="{}_reader_qos" base_name="qosLibrary::TransientDurability"/>'.format(tTmp[1]))
        configFile.append('        </data_reader>')
    configFile.append('      </subscriber>')
    configFile.append('    </domain_participant>')
    configFile.append('  </participant_library>')
    configFile.append('</dds>')

    # write to file
    if not typeFileName.endswith('.xml'):
        typeFileName = typeFileName + '.xml'
    f = open(typeFileName, "w")
    for line in configFile:
        try:
            f.write(line + '\n')
        except Exception:
            pass
    f.close()
    return typeFileName
