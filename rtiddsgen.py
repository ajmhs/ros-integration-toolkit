"""Installation discovery and non-interactive RTIDDSGen execution (no GUI imports)."""

import os
import codecs
import platform
import re
import shlex
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Tuple
import xml.etree.ElementTree as ET

from idlp import idltypex


DEFAULT_PARAMETERS = '-language C++11 -create makefiles -create typefiles -d c++11'
PYTHON_PARAMETERS = '-create typefiles -d python'
PYTHON_LABEL = 'IDL + RTIDDSGen Python (Universal)'


@dataclass(frozen=True)
class Installation:
    home: Optional[Path]
    architectures: Tuple[str, ...]
    message: str
    python_available: bool = False


@dataclass(frozen=True)
class Job:
    home: Path
    architecture: str
    parameters: str
    export_directory: Path
    cwd: Path
    idl: Path
    output: Path
    command: Tuple[str, ...]
    idl_exists: bool
    output_nonempty: bool
    python: bool = False


@dataclass(frozen=True)
class Result:
    returncode: Optional[int]
    log: Optional[Path]
    error: str


def discover(saved_home='', manual_home=None):
    candidates = [manual_home] if manual_home is not None else [
        os.environ.get('NDDSHOME', ''), saved_home,
    ]
    messages = []
    for candidate in candidates:
        if not candidate:
            continue
        home = Path(candidate).expanduser().resolve()
        try:
            entries = tuple((home / 'lib').iterdir())
        except (FileNotFoundError, NotADirectoryError):
            messages.append('No lib directory in {}'.format(home))
            continue
        architectures = tuple(sorted(entry.name for entry in entries if entry.is_dir()))
        message = 'Connext: {}'.format(home)
        if not architectures:
            message += ' (no architecture directories found)'
        try:
            version = ET.parse(home / 'rti_versions.xml').findtext('host/base_version', '')
            if not re.fullmatch(r'\d+\.\d+\.\d+(?:\.\d+)?', version.strip()):
                raise ValueError('missing or invalid host/base_version')
            python_available = tuple(int(part) for part in version.strip().split('.')) >= (7, 2, 0)
            message += ' (Connext {})'.format(version.strip())
        except (OSError, ET.ParseError, ValueError) as exc:
            python_available = False
            message += '; Python availability could not be established: {}'.format(exc)
        return Installation(home, architectures, '; '.join(messages + [message]), python_available)
    return Installation(None, (), '; '.join(messages + [
        'Select a Connext installation or set NDDSHOME. GUI-launched VS Code may '
        'not inherit your shell environment.',
    ]))


def _split_windows(text):
    # Windows CRT argument rules, excluding the special executable-name argument.
    arguments = []
    index = 0
    while index < len(text):
        while index < len(text) and text[index] in ' \t':
            index += 1
        if index == len(text):
            break
        value = []
        quoted = False
        while index < len(text) and (quoted or text[index] not in ' \t'):
            slashes = 0
            while index < len(text) and text[index] == '\\':
                slashes += 1
                index += 1
            if index < len(text) and text[index] == '"':
                value.extend('\\' * (slashes // 2))
                if slashes % 2:
                    value.append('"')
                elif quoted and index + 1 < len(text) and text[index + 1] == '"':
                    value.append('"')
                    index += 1
                else:
                    quoted = not quoted
                index += 1
            else:
                value.extend('\\' * slashes)
                if index < len(text) and (quoted or text[index] not in ' \t'):
                    value.append(text[index])
                    index += 1
        if quoted:
            raise ValueError('Unclosed double quote in RTIDDSGen parameters')
        arguments.append(''.join(value))
    return arguments


def parse_parameters(text, architecture, windows=None):
    if '\0' in text or '\n' in text or '\r' in text:
        raise ValueError('Parameters must be one line and contain no NUL characters')
    if windows is None:
        windows = os.name == 'nt'
    arguments = _split_windows(text) if windows else shlex.split(text)
    arguments = [arg.replace('${CONNEXTDDS_ARCH}', architecture) for arg in arguments]
    if any('${' in arg for arg in arguments):
        raise ValueError('Unresolved placeholder in RTIDDSGen parameters')
    if any(arg.split('=', 1)[0].lower() in ('-platform', '-example')
           for arg in arguments):
        raise ValueError('-platform and -example are controlled by the architecture dropdown')
    if arguments.count('-d') != 1:
        raise ValueError('Specify exactly one -d output directory')
    index = arguments.index('-d')
    if index + 1 == len(arguments) or not arguments[index + 1] or arguments[index + 1].startswith('-'):
        raise ValueError('-d requires an output directory')
    return arguments, arguments[index + 1]


def launcher_command(home, arguments, windows=None):
    if windows is None:
        windows = os.name == 'nt'
    native = home / 'bin' / ('rtiddsgen.exe' if windows else 'rtiddsgen')
    if native.is_file() and (windows or os.access(native, os.X_OK)):
        return [str(native)]
    if not windows:
        raise ValueError('RTIDDSGen launcher is missing or not executable: {}'.format(native))
    if not (home / 'bin' / 'rtiddsgen.bat').is_file():
        raise ValueError('No RTIDDSGen launcher found in {}'.format(home / 'bin'))

    # Do not evaluate editable arguments through cmd.exe/rtiddsgen.bat.
    java = Path(os.environ.get('JREHOME', str(home / 'resource/app/jre'))) / 'bin/java.exe'
    if not java.is_file():
        runtimes = sorted((home / 'resource/app/jre').glob('*/bin/java.exe'))
        machine = platform.machine().lower()
        host = 'arm64' if machine in ('arm64', 'aarch64') else 'x64'
        matching = [path for path in runtimes if path.parent.parent.name.lower().startswith(host)]
        if len(matching) != 1:
            raise ValueError('Cannot identify the Windows Java runtime; set JREHOME to its directory')
        java = matching[0]
    dotnet = any(arg.lower() == 'c#' for arg in arguments)
    name = 'rtiddsgen_dotnet' if dotnet and (
        home / 'resource/app/lib/java/rtiddsgen_dotnet.jar'
    ).is_file() else 'rtiddsgen2'
    jar = home / 'resource/app/lib/java' / (name + '.jar')
    resources = home / 'resource/app/app_support' / (
        'rtiddsgen_dotnet' if name == 'rtiddsgen_dotnet' else 'rtiddsgen'
    )
    if not jar.is_file() or not resources.is_dir():
        raise ValueError('Unsupported Windows Java generator layout: {} / {}'.format(jar, resources))
    return [str(java), '-DNDDSHOME={}'.format(home),
            '-DNDDS_RESOURCE_DIR={}'.format(resources), '-jar', str(jar)]


def _inside(path, parent):
    return path == parent or parent in path.parents


def _check_writable(path):
    while not path.exists():
        path = path.parent
    if not path.is_dir() or not os.access(path, os.W_OK | os.X_OK):
        raise ValueError('Export destination is not a writable directory: {}'.format(path))


def prepare_job(home, architecture, parameters, export_directory, filename, python=False):
    if (not filename or filename in ('.', '..') or filename.endswith((' ', '.'))
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', filename)
            or filename.split('.')[0].upper() in (
                'CON', 'PRN', 'AUX', 'NUL',
                *('COM{}'.format(n) for n in range(1, 10)),
                *('LPT{}'.format(n) for n in range(1, 10)),
            )):
        raise ValueError('Use a plain, valid filename without path separators')
    installation = discover(manual_home=str(home))
    if python and (architecture != 'universal' or not installation.python_available):
        raise ValueError('Python Universal export requires Connext >= 7.2.0 with valid version metadata')
    if (not python and architecture not in installation.architectures) or installation.home is None:
        raise ValueError('Architecture is no longer installed: {}'.format(architecture))
    if '/' in architecture or '\\' in architecture or architecture in ('.', '..'):
        raise ValueError('Invalid architecture directory name')
    arguments, output_name = parse_parameters(parameters, architecture)
    if python:
        if any(arg.split('=', 1)[0].lower() == '-language' for arg in arguments):
            raise ValueError('-language Python is controlled by the Python export option')
        arguments[0:0] = ['-language', 'Python']
    root = Path(export_directory).expanduser().resolve()
    cwd = (root / architecture).resolve()
    if not _inside(cwd, root):
        raise ValueError('Architecture directory escapes the export directory')
    output = (cwd / output_name).resolve()
    if not _inside(output, cwd):
        raise ValueError('-d must resolve inside {}'.format(cwd))
    idl = cwd / (filename if filename.endswith('.idl') else filename + '.idl')
    if idl.is_symlink() or (idl.exists() and not idl.is_file()):
        raise ValueError('Input IDL must be a regular file, not a symlink or directory')
    _check_writable(cwd)
    _check_writable(output)
    command = launcher_command(installation.home, arguments)
    # Keep both architecture switches enforced even when other flags are edited.
    language_end = 2 if arguments and arguments[0].lower() == '-language' and len(arguments) > 1 else 0
    arguments[language_end:language_end] = ['-platform', architecture, '-example', architecture]
    command.extend(arguments + [str(idl)])
    return Job(installation.home, architecture, parameters, root, cwd, idl,
               output, tuple(command), idl.exists(),
               output.exists() and any(output.iterdir()), python)


def describe_job(job):
    command = subprocess.list2cmdline(job.command) if os.name == 'nt' else shlex.join(job.command)
    return 'Architecture: {}\nInput IDL: {}\nWorking directory: {}\nOutput: {}\n\n{}'.format(
        job.architecture, job.idl, job.cwd, job.output, command,
    )


def run_job(job, records, dds_namespace, emit: Callable[[str], None]):
    """Run on a worker; emit must not call Tk. Never cancel or time out a process."""
    log_path = None
    returncode = None
    try:
        fresh = prepare_job(job.home, job.architecture, job.parameters,
                            job.export_directory, job.idl.name, python=job.python)
        if fresh != job:
            raise ValueError('Installation or output paths changed; review and confirm again')
        job.cwd.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
                mode='w', encoding='utf-8', prefix='rtiddsgen-', suffix='.log',
                dir=job.cwd, delete=False) as log:
            log_path = Path(log.name)
            log.write(describe_job(job) + '\n\n')
            log.flush()
            idltypex.export_idl_type_file(records, str(job.idl), ddsNamespace=dds_namespace)
            emit('IDL exported: {}\nRunning RTIDDSGen...\n'.format(job.idl))
            environment = os.environ.copy()
            environment['NDDSHOME'] = str(job.home)
            log_error = ''
            with subprocess.Popen(
                    job.command, cwd=job.cwd, env=environment,
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT) as process:
                if process.stdout is None:
                    raise RuntimeError('RTIDDSGen stdout pipe was not created')
                # Fixed-size reads bound UI buffering even for a single huge line.
                decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
                while True:
                    chunk = os.read(process.stdout.fileno(), 4096)
                    text = decoder.decode(chunk, final=not chunk)
                    if text:
                        emit(text)
                        if not log_error:
                            try:
                                log.write(text)
                                log.flush()
                            except OSError as exc:
                                log_error = 'Log write failed: {}'.format(exc)
                                emit('\n' + log_error + '\n')
                    if not chunk:
                        break
                returncode = process.wait()
            if not log_error:
                log.write('\nExit code: {}\n'.format(returncode))
            return Result(returncode, log_path, log_error)
    except (OSError, ValueError) as exc:
        error = str(exc)
        if log_path is not None:
            try:
                with log_path.open('a', encoding='utf-8') as log:
                    log.write('\nRun incomplete: {}\nExit code: {}\n'.format(error, returncode))
            except OSError as log_exc:
                error += '; cannot append diagnostics to log: {}'.format(log_exc)
        emit('\nRun incomplete: {}\n'.format(error))
        return Result(returncode, log_path, error)
