from contextlib import closing
import shutil
import sqlite3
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


@pytest.fixture
def full_draft(assets, tmp_path, league_config):
    from draftcompass.data.pack import canonical_digest
    from draftcompass.draft.replay import new_draft
    from draftcompass.league.config import import_config

    pack = tmp_path / 'full-pack.sqlite'
    shutil.copyfile(assets / 'demo-pack.sqlite', pack)
    with closing(sqlite3.connect(pack)) as conn:
        for rank in range(9, 301):
            uid = f'fixture-{rank:03}'
            name = f'Fixture Player {rank:03}' if rank != 221 else 'Unranked Fixture Prospect'
            conn.execute("INSERT INTO player VALUES (?, 'player', ?, 'RB', NULL, NULL, NULL)", (uid, name))
            if rank != 221:
                conn.execute("INSERT INTO adp_entry VALUES ('demo-adp', ?, ?, ?, NULL, NULL, NULL, NULL, NULL, ?, 'DET', 'RB')",
                             (uid, rank, str(rank), name))
        digest = canonical_digest(conn)
        conn.execute('UPDATE data_pack SET pack_id = ?, digest = ?', (f'dp-{digest[:12]}', digest))
        conn.commit()
    workspace = tmp_path / 'full-workspace.sqlite'
    version = import_config(workspace, league_config)['version_id']
    new_draft(workspace, version, pack, kind='practice', draft_id='full-draft')
    return workspace, 'full-draft', pack
