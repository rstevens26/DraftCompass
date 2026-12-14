from pathlib import Path
import subprocess
import sys

import pytest


@pytest.fixture(scope='module')
def assets(tmp_path_factory):
    root = Path(__file__).parents[2]
    path = tmp_path_factory.mktemp('spike') / 'assets'
    subprocess.run([sys.executable, str(root / 'tools/build_spike_assets.py'), str(path)], check=True)
    return path
