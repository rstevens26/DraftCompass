"""Read the build version without scanning an upgraded installation for metadata."""

from importlib.metadata import version
from pathlib import Path
import re
import sys

from draftcompass.data.inputs import DataError


def app_version():
    if getattr(sys, 'frozen', False):
        path = Path(sys._MEIPASS) / 'spike-assets' / 'version.txt'
        value = path.read_text(encoding='ascii').strip()
    else:
        value = version('draftcompass')
    if not value or not re.fullmatch(r'(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}', value):
        raise DataError('Invalid DraftCompass version. Reinstall the application.')
    return value
