"""Collect the notices for the Windows pilot artifact from installed packages."""

import argparse
from importlib.metadata import distribution
from pathlib import Path
import platform
import shutil
import sqlite3
import sys
from zipfile import ZipFile

PACKAGES = ('pywebview', 'pythonnet', 'clr-loader', 'cffi', 'pycparser', 'proxy_tools', 'bottle', 'typing_extensions', 'PyInstaller')


def collect(destination, sdk):
    destination.mkdir(exist_ok=True)
    versions = [f'CPython {platform.python_version()}', f'SQLite {sqlite3.sqlite_version} (public domain)',
                'WebView2 SDK 1.0.3856.49 (Microsoft license and notice included)',
                'Microsoft Edge WebView2 Runtime and .NET Framework are system dependencies.',
                'The package includes fictional data only.']
    for package in PACKAGES:
        metadata = distribution(package)
        qualifier = ' (build tool; bootloader bundled)' if package == 'PyInstaller' else ''
        versions.append(f'{metadata.metadata["Name"]} {metadata.version}{qualifier}')
        notices = [path for path in metadata.files or () if '.dist-info' in str(path)
                   and path.name.lower().startswith(('license', 'copying', 'notice'))]
        if not notices and metadata.metadata.get('License'):
            (destination / f'{package}-license.txt').write_text(metadata.metadata['License'], encoding='utf-8')
        for index, license_path in enumerate(notices):
            shutil.copyfile(license_path.locate(), destination / f'{package}-{index}-{license_path.name}')
    shutil.copyfile(Path(sys.base_prefix) / 'LICENSE.txt', destination / 'Python-LICENSE.txt')
    with ZipFile(sdk) as files:
        for name in ('LICENSE.txt', 'NOTICE.txt'):
            (destination / f'WebView2-{name}').write_bytes(files.read(name))
    (destination / 'DEPENDENCIES.txt').write_text('\n'.join(versions) + '\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    parser.add_argument('sdk', type=Path)
    args = parser.parse_args()
    collect(args.destination, args.sdk)
