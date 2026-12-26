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


@pytest.fixture(autouse=True)
def isolated_app_data(tmp_path, monkeypatch):
    monkeypatch.setenv('DRAFTCOMPASS_DATA_DIR', str(tmp_path / 'app-data'))
