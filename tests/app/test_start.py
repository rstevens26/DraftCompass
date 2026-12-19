from contextlib import closing
import json
import os
from shutil import copyfile

import pytest

from draftcompass.app.board import render_start_page
from draftcompass.app.instance import workspace_instance
from draftcompass.app import sample as sample_module
from draftcompass.app.sample import SamplePractice
from draftcompass.app.start import StartBridge
from draftcompass.data.inputs import DataError
from draftcompass.draft.replay import submit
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


def start_page(browser, assets, bridge, *, pause_first_acknowledgment=False):
    template = (assets / 'desktop.html').read_text(encoding='utf-8')
    procedures = {method.__name__: method for method in bridge.methods()}
    page = browser.new_page(offline=True, viewport={'width': 960, 'height': 600})
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.expose_function('dispatchLocal', lambda packet: {'id': packet[2], 'response': procedures[packet[0]](*packet[1])})
    page.evaluate('''pauseFirstAcknowledgment => {
        const transport = new EventTarget();
        transport.postMessage = async (packet) => {
          if (pauseFirstAcknowledgment && packet[0] === 'acknowledge') {
            pauseFirstAcknowledgment = false;
            await new Promise(resolve => { window.releaseInitialAcknowledgment = resolve; });
          }
          transport.dispatchEvent(new MessageEvent('message', {data: await dispatchLocal(packet)}));
        };
        window.chrome ??= {};
        window.chrome.webview = transport;
    }''', pause_first_acknowledgment)
    page.set_content(render_start_page(template, bridge.startup_id))
    page.evaluate('''() => chrome.webview.dispatchEvent(new MessageEvent('message', {data:{ready:true}}))''')
    return page, errors


def test_keyboard_start_page_selects_known_pack_and_reopens_draft(assets, tmp_path):
    playwright = pytest.importorskip('playwright.sync_api')
    workspace_path = tmp_path / 'work.sqlite'
    copyfile(assets / 'demo-workspace.sqlite', workspace_path)
    files = iter([workspace_path, assets / 'demo-pack.sqlite'])
    with (
        closing(StartBridge(tmp_path / 'missing.sqlite', tmp_path / 'packs')) as bridge,
        playwright.sync_playwright() as runtime,
    ):
        bridge.bind_picker(lambda: next(files))
        browser = runtime.chromium.launch(executable_path=os.environ.get('DRAFTCOMPASS_TEST_CHROMIUM'))
        page, errors = start_page(browser, assets, bridge)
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


def open_sample(bridge, mode='resume'):
    catalog = bridge.drafts(bridge.startup_id)['value']
    return bridge.start_sample(bridge.startup_id, catalog['catalog_id'], mode)


def test_sample_start_preserves_personal_files_and_retries_once(assets, tmp_path):
    own_workspace, own_pack = tmp_path / 'personal.sqlite', tmp_path / 'personal-pack.sqlite'
    copyfile(assets / 'demo-workspace.sqlite', own_workspace)
    copyfile(assets / 'demo-pack.sqlite', own_pack)
    originals = [path.read_bytes() for path in (own_workspace, own_pack)]
    sample = SamplePractice(tmp_path, assets)
    with (
        closing(StartBridge(own_workspace, tmp_path / 'packs', sample=sample)) as bridge,
        closing(StartBridge(own_workspace, tmp_path / 'packs', sample=sample)) as second,
    ):
        catalog = bridge.drafts(bridge.startup_id)['value']
        assert catalog['workspace_ready'] and not catalog['sample_started']
        args = (bridge.startup_id, catalog['catalog_id'], 'resume')
        assert not bridge.start_sample(*args[:2], 'live')['ok']
        assert not bridge.start_sample(*args[:2], 'new')['ok']
        opened = bridge.start_sample(*args)['value']
        assert bridge.start_sample(*args)['value'] == opened
        assert not open_sample(second)['ok']
        assert opened['view']['board']['player_matches'] == 220
        assert opened['view']['board']['league_name'] == 'Sample practice'
        old_id = opened['view']['board']['draft_id']
        submit(sample.workspace_path, old_id, sample.pack_path, 'pick_confirmed', 'first', 0, 1, '01', 'demo-1')
        resumed_catalog = bridge.home(opened['session'])['value']
        assert resumed_catalog['sample_started']
        resumed = open_sample(second)['value']
        assert resumed['view']['board']['on_clock']['overall_pick'] == 2
        second.close()
        args = (bridge.startup_id, resumed_catalog['catalog_id'], 'new')
        fresh = bridge.start_sample(*args)['value']
        assert fresh['view']['board']['on_clock']['overall_pick'] == 1
        assert fresh['view']['board']['draft_id'] != old_id
        assert bridge.start_sample(*args)['value'] == fresh
        assert not bridge.board(opened['session'], {'team': None, 'position': None})['ok']
        assert draft_count(sample.workspace_path) == 2
        with workspace(sample.workspace_path) as conn:
            assert conn.execute('SELECT draft_id FROM draft_event').fetchone()[0] == old_id
        assert [path.read_bytes() for path in (own_workspace, own_pack)] == originals


def test_sample_recovers_from_interruption_and_rejects_unknown_or_mismatched_files(assets, tmp_path, monkeypatch):
    sample = SamplePractice(tmp_path, assets)
    with closing(StartBridge(tmp_path / 'missing.sqlite', tmp_path / 'packs', sample=sample)) as bridge:
        def interrupted(*args, **kwargs):
            raise OSError('Sample initialization interrupted')

        with monkeypatch.context() as patch:
            patch.setattr(sample_module, 'new_draft', interrupted)
            assert not open_sample(bridge)['ok']
        assert not sample.folder.exists()
        sample.folder.mkdir()
        personal = sample.workspace_path
        personal.write_bytes(b'Unrecognized file')
        assert not open_sample(bridge)['ok']
        assert list(sample.folder.iterdir()) == [personal] and personal.read_bytes() == b'Unrecognized file'
        personal.unlink()
        sample.folder.rmdir()
        opened = open_sample(bridge)['value']
        bridge.home(opened['session'])
        original = sample.workspace_path.read_bytes()
        copyfile(assets / 'demo-pack.sqlite', sample.pack_path)
        assert not open_sample(bridge)['ok']
        assert sample.workspace_path.read_bytes() == original


def test_sample_can_be_played_offline_and_new_sample_requires_confirmation(assets, tmp_path):
    playwright = pytest.importorskip('playwright.sync_api')
    sample = SamplePractice(tmp_path, assets)
    expect = playwright.expect
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=os.environ.get('DRAFTCOMPASS_TEST_CHROMIUM'))
        with closing(StartBridge(tmp_path / 'missing.sqlite', tmp_path / 'packs', sample=sample)) as bridge:
            page, errors = start_page(browser, assets, bridge)
            expect(page.get_by_role('heading', name='Drafts')).to_be_focused()
            page.keyboard.press('Tab')
            start = page.get_by_role('button', name='Start sample practice', exact=True)
            expect(start).to_be_focused()
            start.press('Enter')
            expect(page.locator('.header-meta')).to_contain_text('Sample practice')
            page.get_by_role('button', name='Other player…').press('Enter')
            search = page.get_by_role('combobox', name='Search players')
            expect(search).to_be_focused()
            search.fill('Sample Prospect')
            expect(page.get_by_role('option', name='Sample Prospect', exact=False)).to_have_count(1)
            search.press('Enter')
            confirm = page.get_by_role('button', name='Confirm Sample Prospect · pick 1')
            expect(confirm).to_be_enabled()
            confirm.press('Enter')
            page.locator('#record-pick').press('Enter')
            expect(page.locator('#pick-number')).to_have_text('2')
            assert not errors
            page.close()
        with closing(StartBridge(tmp_path / 'missing.sqlite', tmp_path / 'packs', sample=sample)) as bridge:
            page, errors = start_page(browser, assets, bridge, pause_first_acknowledgment=True)
            page.get_by_role('button', name='Resume sample practice').press('Enter')
            expect(page.locator('#pick-number')).to_have_text('2')
            page.wait_for_function('typeof window.releaseInitialAcknowledgment === "function"')
            expect(page.locator('#return-to-drafts')).to_be_hidden()
            page.evaluate('() => window.releaseInitialAcknowledgment()')
            home = page.get_by_role('button', name='Drafts', exact=True)
            expect(home).to_be_enabled()
            home.press('Enter')
            expect(page.get_by_role('heading', name='Drafts')).to_be_focused()
            personal = tmp_path / 'personal.sqlite'
            copyfile(assets / 'demo-workspace.sqlite', personal)
            bridge.bind_picker(lambda: personal)
            page.get_by_role('button', name='Open workspace…').press('Enter')
            expect(page.get_by_role('button', name='Resume demo')).to_be_visible()
            expect(page.get_by_role('button', name='Resume sample practice')).not_to_have_class('control primary')
            new = page.get_by_role('button', name='Start a new sample practice')
            new.press('Enter')
            dialog = page.get_by_role('dialog', name='Start a new sample practice?')
            expect(dialog.get_by_role('button', name='Cancel')).to_be_focused()
            page.keyboard.press('Escape')
            expect(new).to_be_focused()
            assert draft_count(sample.workspace_path) == 1
            new.press('Enter')
            dialog.get_by_role('button', name='Start new sample').press('Enter')
            expect(page.locator('#pick-number')).to_have_text('1')
            assert draft_count(sample.workspace_path) == 2 and not errors
        browser.close()
