"""Regressions specific to bundling a read-only board."""

import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

from draftcompass.app.__main__ import main
from draftcompass.app.board import load_board, render_board
from draftcompass.data.inputs import DataError
from draftcompass.draft.replay import submit

ROOT = Path(__file__).parents[2]


@pytest.fixture(scope='module')
def assets(tmp_path_factory):
    path = tmp_path_factory.mktemp('spike') / 'assets'
    subprocess.run([sys.executable, str(ROOT / 'tools/build_spike_assets.py'), str(path)], check=True)
    return path


def test_headless_bundle_without_window(assets, tmp_path):
    evidence = tmp_path / 'evidence.json'
    assert main(['--self-test', '--asset-dir', str(assets), '--evidence', str(evidence)]) == 0
    result = json.loads(evidence.read_text(encoding='utf-8'))
    assert result['status'] == 'passed'
    assert result['visible_window'] is False
    assert result['pick'] == 1


def test_embed_local_data_as_inert_json(assets):
    display_name = '</script><script>alert(1)</script>\u2028<> &'
    template = (assets / 'board.html').read_text(encoding='utf-8')
    html = render_board(template, {'player': display_name})
    document = re.search(r'<script id="draft-data" type="application/json">(.*?)</script>', html)[1]
    assert json.loads(document) == {'player': display_name}
    assert display_name not in html
    assert html.count('<script>') == 1
    assert 'Phins Up' not in html
    assert '<a ' not in html
    assert 'Content-Security-Policy' in html
    with pytest.raises(DataError, match='Invalid board assets'):
        render_board(template.replace('type="button" disabled', 'type="button"'), {})


def test_advanced_draft_and_bad_pack(assets, tmp_path):
    path = tmp_path / 'local.sqlite'
    path.write_bytes((assets / 'demo-workspace.sqlite').read_bytes())
    pack = assets / 'demo-pack.sqlite'
    submit(path, 'demo', pack, 'pick_confirmed', 'test-pick', 0, 1, '01', 'demo-1')
    before = path.read_bytes()
    data = load_board(path, 'demo', pack)
    assert data['pick']['number'] == 2
    assert data['lastPick'] == 'Sample Runner A'
    assert data['players'][0]['uid'] == 'demo-2'
    assert data['rosterSize'] == 1
    assert path.read_bytes() == before
    with pytest.raises(DataError, match='needs data pack'):
        load_board(path, 'demo', tmp_path / 'absent.sqlite')
