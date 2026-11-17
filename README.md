# ros-integration-toolkit
Tool to improve ROS 2 systems by creating interoperable Connext enhancements.

This toolkit provides a GUI and a standalone headless ROS 2 to IDL converter.
The GUI has facilities to:  
1. Scan a chosen file system path for data type definition files (presently ROS type (.msg, .srv, .action))
2. Normalize the file contents and store the data types and members in a database (SQLite3)
3. Search and select data types from the database
4. Export source, build, and configuration files for RTI Connext applications and ecosystem components.
5. Optionally run an installed RTIDDSGen to generate native-language code or,
   with Connext >= 7.2.0, portable Python types and examples.

## Requirements

- Python 3 with standard-library `sqlite3` support.
- Tkinter for the GUI only. Depending on the Python distribution, Tkinter may
  need to be installed separately. The headless converter does not import it.
- An RTI Connext installation with working RTIDDSGen host tools only when using
  **IDL + RTIDDSGen** exports. Connext is not required for scanning or IDL-only
  conversion. Python generation requires Connext **7.2.0 or newer**.
- Optional: `xmllint` on `PATH` and the selected Connext installation's local
  schemas for schema validation of Connector, Routing, and Recording XML exports.
  These exports also work without Connext or `xmllint`, explicitly marked as
  **Not schema-validated**.

The toolkit itself requires no third-party Python packages; `sqldb` is a local
toolkit module. Generated applications have their own Connext runtime requirements.
A starter database is included in `dbfiles/ros2h.db`, scanned from an unmodified
ROS 2 'Humble Hawksbill' source installation.

## Launching the Toolkit
From the repository root, launch using Python 3:

    python3 scan_ui.py

The GUI uses `trace_add("write", ...)` for query filters, supporting Tcl 9
without the deprecated Tkinter `trace()` API.

A GUI application will be displayed:  

![Toolkit Screenshot](images/screenshot.png)

The right side of the application is a type preview pane, and the left
side is a tabbed interface for Scanning, Querying, and Editing the data type info, as well as a list view of
the currently-loaded data types from the database file(s).   Click on the list column headers to sort.

## Menus and Tabs

**File Menu** has options to unload the currently-loaded databases, and to load additional databases into the
GUI viewer.  Note that multiple databases can be loaded.
Older databases are automatically upgraded when opened to support member comments;
existing records are preserved with empty comments. The database must be writable
for this one-time upgrade.

**Scan for Types Tab**  
Use this tab to scan your local file system for ROS data type definition files (currently supporting files 
ending in `.msg`, `.srv`, or `.action`).

 - **Scan Path..** sets the directory location to begin the scan; all files and folders in this path are scanned recursively.
 - **Tags:** adds a text 'tag' entry to the scanned data types.  Tags are used to help speed searches in large data sets.
 - **File Types**: presently supporting ROS data type files only.  More file types are in development.
 - **Strip Comments**: the parser attempts to include comments from the ROS data type files and apply them to the output. Set this to disable comment parsing
 - **Output Path** selects where to write the resulting database file.
 - **.db File Name** the name assigned to the resulting database file.
 - **Start Scan** launches the scan of the filesystem per the above settings.

Blank, whitespace-only, and comment-only lines are ignored without typename
parse errors. Existing errors for malformed nonempty type declarations remain.

**Query & Export Tab**  
Use this tab to filter the displayed list of types, and to select export options and locations.  
Filters are case-sensitive.  
Export File Name is automatically generated when selecting data types, but can be entered directly by the user.  
Export options include:
 - **IDL Types File**: Exports the selected types as IDL (Interface Description Language), can be used with RTIDDSGen to generate typesupport code in a variety of programming languages.
 - **Strip dds_ namespace**: Exports the selected types without the dds_ namespace which is now not mandatory thanks to the ROS aliasing improvements in Connext 7.5.0. Applies to type declarations, member references, and type registrations in exported configurations.
 - **XML Types File**: Exports the selected types as XML, can be used with RTI Admin Console and other RTI ecosystem components.
 - **Routing Service Config File**: Creates a template-based configuration XML for RTI Routing Service, with one route per selected type from domain 0 to domain 1. Customize the topic names, direction, and domains for your system.
 - **Recording Service Config File**: Creates a configuration XML file for RTI Recording Service for the selected topics.
 - **Connector Python Application**: Creates a configuration XML and Python source file, ready-to-run with RTI Connector to publish the selected data types, and ready for user customization such as adding subscribers or setting / getting the topic data values.
 - **IDL + RTIDDSGen (\<architecture\>)**: Exports IDL and runs the installed RTIDDSGen for that target. One additional option appears per directory discovered under the selected Connext installation's `lib` directory.
 - **IDL + RTIDDSGen Python (Universal)**: Available for Connext 7.2.0 or newer; exports IDL and generates portable Python types and examples without native build files.

The former **Connext Pro C++11 Application** option has been replaced by the
RTIDDSGen options. The toolkit no longer creates its custom CMake/C++ wrapper
project from the GUI. Its retired generator implementation and the unused
experimental IDL parser have been removed; existing C++ template assets remain.
Scanning still supports ROS `.msg`, `.srv`, and `.action` files, not IDL input.
**Connector Python Application** remains a separate XML
and RTI Connector example export; it is not the native Connext Python API generator.

 Note that in most of the above cases, some editing by the user is required to fit their specific application.
 The intent is to get the user onto a buildable/running system using their selected data types as quickly as 
 possible -- typically in a few minutes.


**Edit Tab**  
Use this tab to add/remove tags from the selected data types, and write them back to their respective database files.
This can be helpful to accelerate searching for specific data types in large type databases.

## Editable XML configuration templates

Connector, Routing Service, and Recording Service exports use complete, editable
UTF-8 documents:

| Export | Bundled template |
| --- | --- |
| Connector Python Application | [connector.xml.txt](xmlp/exports/connector.xml.txt) |
| Routing Service Config File | [routing_service.xml.txt](xmlp/exports/routing_service.xml.txt) |
| Recording Service Config File | [recording_service.xml.txt](xmlp/exports/recording_service.xml.txt) |

Select one of these exports to show **XML configuration templates**. To maintain
installation-specific versions, copy the templates into your own directory, edit
them, and select **Choose directory...**. The directory is remembered between
sessions. **Use bundled** restores the shipped templates without modifying your
copies. Custom directories are authoritative: a missing, unreadable, malformed,
or invalid template stops the export with error details; there is no silent
fallback. Only the template for the selected export is required.

The whole document, including QoS, domains, service names, and repeated per-type
sections, can be edited. The small template language needs no additional Python
packages and does not execute Python or shell expressions:

| Placeholder | Meaning |
| --- | --- |
| `{{TYPE_DEFINITIONS}}` | Generated `<types>` XML, including dependencies and the selected namespace setting |
| `{{SCHEMA_LOCATION}}` | Local schema file URI when available; otherwise the bundled default schema URL |
| `{{TYPE_NAME}}` | Selected type's unqualified name, inside a repeat block |
| `{{TYPE_REF}}` | Qualified XML type reference, respecting the namespace checkbox, inside a repeat block |
| `{{INDEX}}` | Zero-based index in the selected-type list, inside a repeat block |

Repeat a section once per selected type using:

```xml
<!-- BEGIN TYPES -->
<register_type name="{{TYPE_REF}}" type_ref="{{TYPE_REF}}"/>
<!-- END TYPES -->
```

Multiple separate repeat blocks are supported; nested blocks, unknown
placeholders, and unmatched markers are errors. Scalar substitutions are
XML-escaped; `TYPE_DEFINITIONS` is inserted as generated XML. Dependencies are
included in the definitions but do not add extra selected-topic repeat entries.
The preview remains a type-definition preview, not a rendered configuration preview.

The bundled Routing template registers types on both participants and creates
one explicit input/output route per type. The Recording template registers types
on its participant and creates a named session. Both use placeholder topic names
`rt/topic_0`, `rt/topic_1`, etc.; change them to your actual ROS topic names.
Connector uses `rt/topic_<TypeName>`. These are starting configurations, not
automatic discovery of your system's domains or topic names.

### Connector companion conventions

Connector still produces `<name>.xml` and `<name>_app.py`. Its Python companion
uses the existing [publisher example template](xmlp/exports/connector_pub.py.txt),
which is not replaced by the XML template directory. Keep these shared names in
custom Connector XML:

- Participant configuration: `MyParticipantLibrary::MyDPart`
- Publisher/writer: `dds{{TYPE_NAME}}Pub::dds{{TYPE_NAME}}Writer`

The exporter checks these names to prevent an XML/Python naming mismatch.
The companion publishes default samples; application-specific sample values and
any subscribers remain user customizations.

### XML validation

All three exports are checked for well-formed XML before writing. When the
selected **RTI Connext installation** contains the corresponding schema under
`resource/schema/` and `xmllint` is available, the exporter also validates against:

- Connector: `rti_dds_profiles.xsd`
- Routing: `rti_routing_service.xsd`
- Recording: `rti_recording_service.xsd`

Validation uses local schemas with network access disabled. Schema errors stop
the export before overwriting output. Missing schemas or `xmllint` do not prevent
export, but the GUI explicitly reports **Not schema-validated** and the reason.
Successful schema checks report **Schema-validated against** the exact schema.
The template panel and export status show the result. Standalone exporter calls
without a validation-report callback emit a warning when unvalidated.

The bundled configurations were checked against Connext 7.7 schemas with multiple
types and both namespace settings. XSD validation checks structure, not live DDS
interoperability or application-specific settings; review and test the result
against your installation. Other XML exporters and the headless converter do not
use these templates.

## IDL + RTIDDSGen exports

### Quick start

1. Load a database or scan ROS definitions, then check the types to export.
2. Set `NDDSHOME` before launching the GUI, or use **Choose installation...**.
3. Select **IDL + RTIDDSGen (\<architecture\>)** or, for an eligible installation,
   **IDL + RTIDDSGen Python (Universal)**.
4. Choose the export directory and filename, review the IDL preview and namespace
   checkbox, and edit generator parameters if needed.
5. Click **Export IDL + Run RTIDDSGen**, review the resolved command and any
   overwrite warnings, and confirm.
6. Check the completion status, generated files, and per-run log. Generation does
   not compile or run the generated applications.

### Installation discovery and native targets

The GUI prefers the installation named by `NDDSHOME`. Use **Choose installation...**
to select another installation for the current session; that choice is remembered
as a fallback when `NDDSHOME` is missing or invalid. GUI-launched VS Code on macOS
may not inherit environment variables set in a terminal.

**Refresh** rescans the installation. All immediate `lib` subdirectories are listed,
including cross-compilation targets; their presence does not guarantee that the
host tools or that target's generator support are installed. Generator errors are
reported rather than silently filtering these candidates. A missing launcher
disables generation but not IDL-only or other exports.

Select **IDL + RTIDDSGen (\<architecture\>)** to preview the IDL and configure generation.
The target's `-platform` and `-example` settings are read-only. Editable parameters
default to:

```text
-language C++11 -create makefiles -create typefiles -d c++11
```

Together these produce the effective defaults:

```text
-language C++11 -platform <architecture> -example <architecture> -create makefiles -create typefiles -d c++11
```

Language and other flags can be changed. One shared parameter template is remembered
across architectures; **Reset to defaults** restores the editable defaults.
Use POSIX quoting on macOS/Linux (for example `-d "generated files"` or
`-I '/path with spaces/includes'`) and Windows native argument quoting on Windows
(for example `-I "C:\ROS includes"`). In quoted Windows arguments, backslashes
immediately before a closing quote must be doubled if they are literal trailing
backslashes. Parameters occupy one line. Shell expressions are not evaluated;
`${CONNEXTDDS_ARCH}` is the only supported placeholder and is substituted after
argument parsing. Do not add `-platform` or `-example` to the editable field.

Exactly one `-d` is required. The working directory and input IDL are under
`<export directory>/<architecture>/`; default generated files are under its
`c++11/` subdirectory. Relative `-d` paths resolve from that working directory.
Absolute paths are accepted only inside the same architecture directory.
Traversal and symlinks escaping that directory are rejected.

**Export IDL + Run RTIDDSGen** requires selected types and a plain filename.
Every launch requires confirmation of the exact command and destinations.
The dialog explicitly warns before replacing existing IDL or running in a
nonempty output directory. Declining does not create export files. IDL is written
atomically, and any write failure prevents generation. The namespace checkbox
applies to the input IDL, including references and dependencies.

Generation is non-interactive, with stdin closed. No overwrite flags are added
automatically; RTIDDSGen handles generated-file conflicts according to your flags.
The GUI does not run CMake or compile the result. Generator-version-specific flags,
preprocessor requirements, and other missing host tools are reported in diagnostics.
On Windows a native `rtiddsgen.exe` is preferred; otherwise the application verifies
the installed generator JAR/resources and invokes Java directly, without evaluating
editable arguments through a batch shell. Set `JREHOME` to the Windows Java runtime
directory if its installed location cannot be identified.

The output window shows a bounded tail of the process output. Full combined
stdout/stderr, command, working directory, and exit code are saved to a unique
`rtiddsgen-*.log` file in the architecture directory. Input IDL, logs, and partial
generated files are retained after failure; the GUI marks the run incomplete.
Log-write failures are reported explicitly.

Export-related controls and installation changes are disabled during generation,
but the UI remains responsive. **There is no Cancel button or timeout, and the
application cannot be closed normally until generation finishes.** A stuck
generator therefore requires intervention outside the application.

### Python generation (Connext >= 7.2.0)

The GUI checks the selected installation's Connext product version in
`rti_versions.xml` (`host/base_version`), not the separate RTIDDSGen tool version.
If metadata is missing, unreadable, or invalid, the installation status explains
why Python availability could not be established; other exports remain available.
Refresh or choose an installation to recompute availability.
If the currently selected target becomes unavailable after Refresh or an
installation change, the GUI falls back to **IDL Types File** with an explanation.

Eligible installations offer exactly one **IDL + RTIDDSGen Python (Universal)**
option, independent of the number of native architecture directories. It does
not require `lib/universal` or any native architecture directory.
The enforced settings are `-language Python -platform universal -example universal`.
The editable defaults are `-create typefiles -d python`, producing:

```text
-language Python -platform universal -example universal -create typefiles -d python
```

Universal is shown with a capital U in the UI, but the command uses lowercase
`universal` as specified by RTIDDSGen help. Universal examples do not generate
makefiles or project files, so the Python defaults omit `-create makefiles`.
Python parameters are saved separately from the existing architecture-specific
parameter template; switching options preserves both. Reset restores the defaults
for the selected option. Do not add `-language` to Python's editable parameters.

Input IDL and logs go under `<export directory>/universal/`; generated Python
files go into its `python/` subdirectory by default. Existing namespace handling,
dependency collection, confirmations, output containment, and failure handling
apply unchanged. No Python packages are needed merely to generate these files.
Running the generated examples separately requires a compatible RTI Connext DDS
Python API installation (`rti.connextdds`), its supported Python runtime, and any
runtime/license configuration required by that installation. Follow the generated
README and the installed Connext Python documentation. The toolkit does not
install those dependencies or run the generated examples.

For an input filename of `Example.idl`, default Python output is:

```text
<export directory>/
  universal/
    Example.idl
    rtiddsgen-<unique suffix>.log
    python/
      Example.py
      Example_program.py
      Example_publisher.py
      Example_subscriber.py
      README.txt
      USER_QOS_PROFILES.xml
```

The exact generated files depend on the installed generator and edited flags.
The defaults were verified with Connext 7.7.0.1.

## Standalone headless conversion

`scan_headless.py` remains independent of Tkinter, Connext installation discovery,
and RTIDDSGen. It scans the ROS definitions under `AMENT_PREFIX_PATH` and writes
per-type IDL, preserving package directories:

```sh
AMENT_PREFIX_PATH=/path/to/ros python3 scan_headless.py /path/to/output false
```

The optional final argument controls inclusion of `dds_` (default `true`).
The converter uses `headless.db` in its working directory and never invokes the
generator. Neither Connext nor `NDDSHOME` is required for IDL-only conversion.

## Verification

Run the regression suite from the repository root:

```sh
python3 -m unittest discover -s tests -v
```

Tests cover generator discovery and version gating, parameter handling,
confirmations, namespace behavior, logging/failure handling, and standalone
headless message/service/action conversion. GUI tests require a usable Tk display.
Real C++11 and Python generation through the GUI has been verified on macOS.
Native Windows/Linux execution remains unverified; Windows quoting and
native/Java command-layout cases are covered by automated tests.

## Questions / Comments
Please visit the RTI Community pages for ROS at: https://community.rti.com/ros for more information or to post a question or comment.  
RTI customers can also open a tech support incident or contact their local RTI representatives.  
