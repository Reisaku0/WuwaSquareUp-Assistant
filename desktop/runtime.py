"""Build the Windows desktop engine from a clean subset of OK-WW 4.0.3.

Only the build machine needs OK-WW. Do not copy its working directory,
configuration, browser caches, generated COM wrappers or live screenshots.
"""
import argparse
import base64
import csv
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from email.parser import BytesParser

WHEELS = Path(__file__).resolve().parents[1] / '.cache' / 'desktop-build' / 'wheels'
# The minimal OK-WW Qt distribution omits the browser. Mixing its Core with
# an old WebEngine results in a loader failure even though find_spec succeeds.
QT = {
    'shiboken6-6.12.0': 'a1906cb8116869178c64b6bab52623bbc8b4ceed7b30bfc3c9aa0f6e67f6438e',
    'pyside6_essentials-6.12.0': 'c9a95102aa23c1f86516a30d5a9be37552d324eee7e567eb7508973f1218cb42',
    'pyside6_addons-6.12.0': '98d8d62010da6605344cee83e5c96fb846170a1f2d924523f10f5d92078b02b0',
    'pyside6_webengine-6.12.0.140': 'f9b61b1d457a591ee590a6b80515f25a3e61e2576a2a0a70566380f9d9de4ab0',
}
MODULES = set("""
    Core Gui Widgets Svg SvgWidgets Network PrintSupport WebChannel
    Positioning Quick QuickWidgets Qml QmlModels QmlMeta QmlWorkerScript
    OpenGL OpenGLWidgets WebEngineCore WebEngineWidgets Xml
""".split())
PACKAGE_NAMES = """
    greenlet numpy ok_opencv_minimal onnxocr_ppocrv6 openvino_minimal
    openvino_telemetry packaging pillow playwright psutil pyclipper
    pydirectinput pywin32 shapely typing_extensions requests urllib3
    idna charset_normalizer certifi pynput six mouse
""".split()
ROOT_FILES = """
    python.exe pythonw.exe python312.dll python3.dll vcruntime140.dll
    vcruntime140_1.dll LICENSE.txt
""".split()


def sha256(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').digest()


def fetch(package, digest):
    name, version = package.split('-')
    filename = package + '-cp310-abi3-win_amd64.whl'
    path = WHEELS / filename
    WHEELS.mkdir(parents=True, exist_ok=True)
    if not path.is_file():
        with urllib.request.urlopen(f'https://pypi.org/pypi/{name}/{version}/json', timeout=30) as info:
            url = next(row['url'] for row in json.load(info)['urls'] if row['filename'] == filename)
        if not url.startswith('https://files.pythonhosted.org/'):
            raise ValueError(f'Unexpected wheel source for {name}')
        with tempfile.TemporaryDirectory(dir=WHEELS) as tmp:
            temporary = Path(tmp) / filename
            with urllib.request.urlopen(url, timeout=90) as stream, temporary.open('wb') as out:
                shutil.copyfileobj(stream, out)
            if sha256(temporary).hex() != digest:
                raise ValueError(f'Qt download failed verification: {filename}')
            temporary.rename(path)
    if sha256(path).hex() != digest:
        raise ValueError(f'Invalid Qt wheel: {filename}')
    return path


def unused_component(path):
    """Shared by clean builds and packaging from an older verified staging tree."""
    return path.as_posix() in {
        'PySide6/opengl32sw.dll', 'PySide6/resources/qtwebengine_devtools_resources.pak',
        'PySide6/QtOpenGL.pyd', 'PySide6/QtOpenGLWidgets.pyd',
    } or path.match('PIL/_avif*.pyd')


def qt_file(path):
    key = path.as_posix()
    if unused_component(path):
        return False
    if path.parts[0].endswith('.dist-info'):
        return True
    if key.startswith('shiboken6/'):
        return path.suffix in ('.py', '.pyd', '.dll')
    if not key.startswith('PySide6/'):
        return False
    if key.startswith('PySide6/plugins/'):
        return path.parts[2] in ('imageformats', 'iconengines', 'styles', 'tls', 'networkinformation') or path.name == 'qwindows.dll'
    if key.startswith('PySide6/translations/'):
        return path.name in ('qt_zh_CN.qm', 'qtbase_zh_CN.qm', 'en-US.pak', 'zh-CN.pak')
    if key.startswith('PySide6/resources/'):
        return '.debug.' not in key
    if key.startswith('PySide6/support/'):
        return path.suffix == '.py'
    if len(path.parts) != 2:
        return False
    if path.name.startswith('Qt6') and path.suffix == '.dll':
        return path.stem[3:] in MODULES
    if path.name.startswith('Qt') and path.suffix == '.pyd':
        return path.stem[2:] in MODULES
    return (path.suffix in ('.py', '.json') or path.name.startswith(('msvcp', 'concrt', 'pyside6'))
            and path.suffix == '.dll' or path.name == 'QtWebEngineProcess.exe')


def framework_files(root):
    yield root / 'config.py'
    for package in ('ok', 'src'):
        for file in (root / package).rglob('*.py'):
            relative = file.relative_to(root / package)
            if len(relative.parts) <= 1 or relative.parts[0] in (
                    'core', 'util', 'device', 'capture', 'feature', 'task',
                    'rotypes', 'char', 'combat', 'scene', 'ocr'):
                yield file
    yield from (root / 'assets' / 'templates').glob('*.png')


def included(path):
    if (unused_component(path) or '..' in path.parts or path.is_absolute() or ':' in str(path)
            or any(t.lower() in ('__pycache__', 'test', 'tests', 'demos', 'demo', 'samples',
                                 'examples', 'doc', 'docs', 'include') for t in path.parts)
            or path.suffix in ('.pyc', '.pyo', '.pyi', '.h', '.hpp', '.lib', '.pdb', '.chm')):
        return False
    if path.parts[0].endswith('.dist-info'):
        return path.name not in ('direct_url.json', 'REQUESTED', 'INSTALLER')
    if path.parts[0] in ('adodbapi', 'isapi', 'win32comext'):
        return False
    if path.parts[0] == 'onnxocr' and path.suffix == '.ttf':
        return False
    if path.parts[0] == 'openvino' and (path.name.startswith('openvino_intel_npu_') or path.name == 'cache.json'):
        return False
    return True


def copy(path, root, dest):
    if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(root):
        raise ValueError(f'Unexpected build input {path.name}')
    out = dest / path.relative_to(root)
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, out)


def finalize_helpers(dest):
    runtime = dest / 'python'
    qt = runtime / 'Lib' / 'site-packages' / 'PySide6'
    # QtWebEngineProcess is a separate Windows executable. It does not
    # inherit Python's per-process DLL search directories.
    for library in ('vcruntime140.dll', 'vcruntime140_1.dll'):
        shutil.copyfile(runtime / library, qt / library)
    browser = dest / 'working' / 'ok' / 'device' / 'capture_methods' / 'browser.py'
    source = browser.read_bytes()
    marker = b'# Modified 2026-12-31 for WuwaBlockDuel: subscribe to Page.loadEventFired via the browser session.\n'
    if b"self.page._session.on('Page.loadEventFired', self._on_page_load)" in source and not source.startswith(marker):
        browser.write_bytes(marker + source)


def assemble(source, dest):
    source = source.resolve(strict=True)
    dest = dest.resolve()
    if dest.is_relative_to(source) or source.is_relative_to(dest):
        raise ValueError('Build output must be separate from the source installation')
    py, work = source / 'python', source / 'working'
    site = py / 'Lib' / 'site-packages'
    target = dest / 'python' / 'Lib' / 'site-packages'
    if dest.exists() and any(dest.iterdir()):
        raise ValueError('Choose a fresh destination for the engine')
    if sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32:
        raise RuntimeError('Build with OK-WW Python 3.12 x64')
    wheels = [fetch(k, v) for k, v in QT.items()]
    for name in ROOT_FILES:
        copy(py / name, source, dest)
    for path in (py / 'DLLs').iterdir():
        if path.suffix in ('.pyd', '.dll') and path.name not in ('tk86t.dll', 'tcl86t.dll', '_tkinter.pyd'):
            copy(path, source, dest)
    for path in (py / 'Lib').rglob('*.py'):
        if path.relative_to(py / 'Lib').parts[0] not in (
                'site-packages', 'ensurepip', 'idlelib', 'test', 'tkinter', 'turtledemo'):
            copy(path, source, dest)
    print('Installing Qt and Chromium resources', flush=True)
    for file in wheels:
        with zipfile.ZipFile(file) as archive:
            for member in archive.namelist():
                path = PurePosixPath(member)
                if not qt_file(path):
                    continue
                archive.extract(member, target)
                # The numerical libraries also need these before Qt is loaded.
                if path.parent.name == 'shiboken6' and path.name.startswith(('msvcp', 'concrt', 'vcruntime')):
                    shutil.copyfile(target / path, dest / 'python' / path.name)
    print('Copying verified site packages', flush=True)
    for package in PACKAGE_NAMES:
        (metadata,) = site.glob(package + '-*.dist-info')
        with (metadata / 'RECORD').open(encoding='utf-8', newline='') as record:
            for key, checksum, size in csv.reader(record):
                path = PurePosixPath(key)
                if not included(path):
                    continue
                src = site / path
                if not checksum:
                    if src.name != 'RECORD' or src.parent != metadata:
                        raise ValueError(f'Unverified package file {key}')
                elif 'sha256=' + base64.urlsafe_b64encode(sha256(src)).decode().rstrip('=') != checksum:
                    raise ValueError(f'Package file changed since installation: {key}')
                copy(src, source, dest)
    for path in framework_files(work):
        copy(path, source, dest)
    finalize_helpers(dest)
    packages = {'CPython': sys.version.split()[0], 'OK-WW': '4.0.3'}
    for metadata in sorted(target.glob('*.dist-info/METADATA')):
        details = BytesParser().parsebytes(metadata.read_bytes(), headersonly=True)
        packages[details['Name']] = details['Version']
    (dest / 'versions.json').write_text(json.dumps(packages, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('Packaged', len(packages), 'components,', sum(f.stat().st_size for f in dest.rglob('*') if f.is_file()) // 2**20, 'MiB')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--dest', required=True, type=Path)
    args = parser.parse_args()
    assemble(args.source, args.dest)
