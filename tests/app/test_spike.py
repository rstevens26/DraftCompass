"""Regressions specific to bundling a read-only board."""

from functools import partial
from importlib.metadata import version
import json
import logging
import re
import sys
from tempfile import NamedTemporaryFile
from types import SimpleNamespace

import pytest

from draftcompass.app.__main__ import main
from draftcompass.app import windows
from draftcompass.app.board import load_board, render_board
from draftcompass.data.inputs import DataError
from draftcompass.draft.replay import submit

def test_headless_bundle_without_window(assets, tmp_path):
    evidence = tmp_path / 'evidence.json'
    assert main(['--self-test', '--asset-dir', str(assets), '--evidence', str(evidence)]) == 0
    result = json.loads(evidence.read_text(encoding='utf-8'))
    assert result['version'] == version('draftcompass')
    assert result['status'] == 'passed'
    assert result['visible_window'] is False
    assert result['pick'] == 1


@pytest.mark.parametrize("failure", [OSError("example WinForms startup error"),
                                     DataError("Timed out waiting for WebView2 initialization.")])
def test_startup_error_reports_path_and_preserves_exception(tmp_path, monkeypatch, failure):
    monkeypatch.setattr(windows, 'platform', SimpleNamespace(system=lambda: 'Windows', machine=lambda: 'AMD64'))
    monkeypatch.setattr(windows, 'NamedTemporaryFile', partial(NamedTemporaryFile, dir=tmp_path))

    def failed_window(*_):
        windows.LOG.info('Loading WinForms and checking the WebView2 renderer')
        logging.getLogger('pywebview').error('pythonnet could not load')
        raise failure

    monkeypatch.setattr(windows, '_open_window', failed_window)
    with pytest.raises(DataError, match='See the startup log') as error:
        windows.show_window(lambda: ('<html></html>', None))
    log, = tmp_path.glob('DraftCompass-startup-*.log')
    assert str(log) in str(error.value)
    text = log.read_text(encoding='utf-8')
    assert 'Loading WinForms' in text
    assert 'pythonnet could not load' in text
    assert str(failure) in text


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


def test_frozen_version_ignores_stale_metadata(assets, tmp_path, monkeypatch):
    assert (assets / 'version.txt').read_text(encoding='ascii') == version('draftcompass')
    stale = tmp_path / 'draftcompass-0.4.0.dist-info'
    stale.mkdir()
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, '_MEIPASS', str(tmp_path), raising=False)
    bundled = tmp_path / 'spike-assets'
    bundled.mkdir()
    (bundled / 'version.txt').write_text('1.2.3', encoding='ascii')
    evidence = tmp_path / 'evidence.json'
    for keep_file in (False, True):
        if keep_file:
            (stale / 'personal.txt').write_text('keep me', encoding='ascii')
        assert windows.app_version() == '1.2.3'
        assert main(['--self-test', '--asset-dir', str(assets), '--evidence', str(evidence)]) == 0
        assert json.loads(evidence.read_text(encoding='utf-8'))['version'] == '1.2.3'


@pytest.mark.parametrize('content', [None, b'', b'   ', b'None', b'1.2', b'01.2.3', b'1.2.3\n4.5.6', b'\xff'])
def test_frozen_self_test_rejects_bad_version(assets, tmp_path, monkeypatch, content):
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, '_MEIPASS', str(tmp_path), raising=False)
    bundled = tmp_path / 'spike-assets'
    bundled.mkdir()
    if content is not None:
        (bundled / 'version.txt').write_bytes(content)
    evidence = tmp_path / 'evidence.json'
    assert main(['--self-test', '--asset-dir', str(assets), '--evidence', str(evidence)]) == 1
    assert not evidence.exists()


@pytest.mark.parametrize(('draft', 'missing', 'message'), [
    ('nope', False, 'Unknown draft: nope'),
    ('demo', True, 'Draft demo needs data pack dp-'),
])
def test_explicit_startup_keeps_draft_diagnostics(assets, tmp_path, monkeypatch, draft, missing, message):
    from draftcompass.app import __main__ as app

    monkeypatch.setattr(windows, 'platform', SimpleNamespace(system=lambda: 'Windows', machine=lambda: 'AMD64'))
    monkeypatch.setattr(windows, 'NamedTemporaryFile', partial(NamedTemporaryFile, dir=tmp_path))
    monkeypatch.setattr(windows, '_open_window', lambda *_: pytest.fail('Unexpected window'))
    errors = []
    monkeypatch.setattr(app, 'report_error', lambda text, visible: errors.append(str(text)))
    path = tmp_path / 'workspace.sqlite'
    path.write_bytes((assets / 'demo-workspace.sqlite').read_bytes())
    pack = tmp_path / 'gone.sqlite' if missing else assets / 'demo-pack.sqlite'
    assert main(['--asset-dir', str(assets), '--workspace', str(path), '--draft', draft, '--pack', str(pack)]) == 1
    error, = errors
    assert error.startswith(message)
    if missing:
        assert 'Restore it from backup or the raw cache' in error
