from contextlib import closing
import json
import os
from shutil import copyfile

import pytest

from draftcompass.app.board import render_start_page
from draftcompass.app.instance import workspace_instance
from draftcompass.app.start import StartBridge
from draftcompass.data.inputs import DataError
from draftcompass.league.workspace import workspace


def draft_count(path):
    with workspace(path) as conn:
        return conn.execute('SELECT COUNT(*) FROM draft').fetchone()[0]


def test_opening_draft_uses_known_inputs_and_invalidates_previous_session(assets, tmp_path):
    workspace_path = tmp_path / 'work.sqlite'
    copyfile(assets / 'demo-workspace.sqlite', workspace_path)
    pack_path = tmp_path / 'pack.sqlite'
    copyfile(assets / 'demo-pack.sqlite', pack_path)
    original = workspace_path.read_bytes()
    with closing(StartBridge(workspace_path, tmp_path / 'packs')) as bridge:
        startup = bridge.startup_id
        catalog = bridge.drafts(startup)['value']
        saved, = catalog['drafts']
        assert not catalog['packs']
        assert not bridge.start(startup, catalog['catalog_id'], 'resume', saved['draft_id'], saved['pack_id'])['ok']
        assert workspace_path.read_bytes() == original

        bridge.bind_picker(lambda: pack_path)
        chosen = bridge.choose_pack(startup)['value']
        assert chosen['packs'] == [saved['pack_id']]
        assert str(tmp_path) not in json.dumps(chosen)
        assert not bridge.start(startup, catalog['catalog_id'], 'resume', saved['draft_id'], saved['pack_id'])['ok']
        opened = bridge.start(startup, chosen['catalog_id'], 'resume', saved['draft_id'], saved['pack_id'])['value']
        assert opened['view']['board']['on_clock']['overall_pick'] == 1
        with pytest.raises(DataError, match='already open'):
            with workspace_instance(workspace_path):
                pytest.fail('Second lock was unexpectedly granted')

        refreshed = bridge.home(opened['session'])['value']
        config, = refreshed['leagues']
        new_args = (startup, refreshed['catalog_id'], 'new', config['version_id'], saved['pack_id'], 'practice')
        created = bridge.start(*new_args)['value']
        assert draft_count(workspace_path) == 2
        assert bridge.start(*new_args)['value'] == created
        assert draft_count(workspace_path) == 2
        assert not bridge.board(opened['session'], {'team': None, 'position': None})['ok']


def test_keyboard_start_page_selects_known_pack_and_reopens_draft(assets, tmp_path):
    playwright = pytest.importorskip('playwright.sync_api')
    workspace_path = tmp_path / 'work.sqlite'
    copyfile(assets / 'demo-workspace.sqlite', workspace_path)
    files = iter([workspace_path, assets / 'demo-pack.sqlite'])
    template = (assets / 'desktop.html').read_text(encoding='utf-8')
    with (
        closing(StartBridge(tmp_path / 'missing.sqlite', tmp_path / 'packs')) as bridge,
        playwright.sync_playwright() as runtime,
    ):
        bridge.bind_picker(lambda: next(files))
        procedures = {method.__name__: method for method in bridge.methods()}
        browser = runtime.chromium.launch(executable_path=os.environ.get('DRAFTCOMPASS_TEST_CHROMIUM'))
        page = browser.new_page(offline=True, viewport={'width': 960, 'height': 600})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.expose_function('dispatchLocal', lambda packet: {'id': packet[2], 'response': procedures[packet[0]](*packet[1])})
        page.evaluate('''() => {
            const transport = new EventTarget();
            transport.postMessage = async (packet) => transport.dispatchEvent(
              new MessageEvent('message', {data: await dispatchLocal(packet)}));
            window.chrome ??= {};
            window.chrome.webview = transport;
        }''')
        page.set_content(render_start_page(template, bridge.startup_id))
        page.evaluate('''() => chrome.webview.dispatchEvent(new MessageEvent('message', {data:{ready:true}}))''')
        playwright.expect(page.get_by_role('heading', name='Drafts')).to_be_focused()
        page.keyboard.press('Tab')
        playwright.expect(page.get_by_role('button', name='Open workspace…')).to_be_focused()
        page.keyboard.press('Enter')
        resume = page.get_by_role('button', name='Resume demo')
        playwright.expect(resume).to_be_disabled()
        page.get_by_role('button', name='Choose data pack…').press('Enter')
        playwright.expect(resume).to_be_enabled()
        assert draft_count(workspace_path) == 1
        resume.press('Enter')
        playwright.expect(page.get_by_role('combobox', name='Search players')).to_be_focused()
        playwright.expect(page.locator('#pick-number')).to_have_text('1')
        page.get_by_role('button', name='Drafts', exact=True).press('Enter')
        playwright.expect(resume).to_be_enabled()
        resume.press('Enter')
        playwright.expect(page.locator('#pick-number')).to_have_text('1')
        assert draft_count(workspace_path) == 1 and not errors
        browser.close()
