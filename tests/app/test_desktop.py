"""Exercise the native action contract and the real JavaScript with real SQLite."""

from contextlib import closing
import json
import os
import shutil
import sqlite3
import subprocess
import sys

import pytest

from draftcompass.advise import canonical_json
from draftcompass.advise.record import RejectedDisplay
from draftcompass.app.board import render_desktop
from draftcompass.app.controller import DraftBridge, DraftController, InvalidRequest
from draftcompass.app.instance import workspace_instance
from draftcompass.app.windows import parse_web_message
from draftcompass.data.inputs import DataError
from draftcompass.draft.replay import show_draft, submit

ALL = {'team': None, 'position': None}


@pytest.fixture
def saved(assets, tmp_path):
    workspace = tmp_path / 'practice.sqlite'
    shutil.copyfile(assets / 'demo-workspace.sqlite', workspace)
    return workspace, 'demo', assets / 'demo-pack.sqlite'


def events(path):
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute('SELECT count(*) FROM draft_event').fetchone()[0]


def displays(path):
    with closing(sqlite3.connect(path)) as conn:
        if conn.execute('PRAGMA user_version').fetchone()[0] < 2:
            return dict(conn.execute('SELECT shown_id, candidates FROM recommendation_shown'))
        return dict(conn.execute('SELECT shown_id, payload FROM recommendation_shown'))


def selected(controller, player='demo-2'):
    return controller.board(controller.session_id, ALL, player)


def confirm(controller, anchor, submission='pick-1', player='demo-2'):
    return controller.confirm(controller.session_id, anchor['display_id'], submission, 0, 1, '01', player)


def test_full_list_filter_slots_and_authoritative_acknowledgment(saved):
    controller = DraftController(*saved)
    initial = controller.board(controller.session_id, ALL)
    assert len(initial['board']['display_slots']) == 8
    assert initial['board']['display_slots'][:5] == initial['board']['ranked']
    assert displays(saved[0]) == {} and events(saved[0]) == 0
    for filters, ranks in [({'team': 'CIN', 'position': None}, [4]), ({'team': 'CHI', 'position': 'QB'}, [])]:
        view = controller.board(controller.session_id, filters)
        assert [item['adp_rank'] for item in view['board']['display_slots'] if item] == ranks
        assert len(view['board']['display_slots']) == 5
        assert controller.acknowledge(controller.session_id, view['display_id'])['retried'] is False
        assert controller.acknowledge(controller.session_id, view['display_id'])['retried'] is True
        assert displays(saved[0])[view['display_id']] == canonical_json(view['board'])
    selection = selected(controller, 'demo-8')
    assert selection['board']['selection']['player']['player_uid'] == 'demo-8'
    assert events(saved[0]) == 0


def test_confirm_binding_retries_and_recovery(saved):
    controller = DraftController(*saved)
    view = selected(controller)
    with pytest.raises(InvalidRequest, match='appear'):
        confirm(controller, view)
    controller.acknowledge(controller.session_id, view['display_id'])
    with pytest.raises(InvalidRequest, match='Choose a player'):
        confirm(controller, view, player='demo-3')
    with pytest.raises(InvalidRequest, match='no longer active'):
        controller.confirm('old-session', view['display_id'], 'pick-1', 0, 1, '01', 'demo-2')
    with pytest.raises(InvalidRequest, match='event sequence'):
        controller.confirm(controller.session_id, view['display_id'], 'pick-1', True, 1, '01', 'demo-2')
    assert events(saved[0]) == 0
    assert not confirm(controller, view)['retried']
    updated = controller.board(controller.session_id, ALL)
    assert updated['board']['on_clock']['overall_pick'] == 2
    assert confirm(controller, view)['retried']
    assert events(saved[0]) == 1
    assert show_draft(*saved)['rosters']['01'] == ['demo-2']
    resumed = DraftController(*saved)
    assert canonical_json(resumed.board(resumed.session_id, ALL)['board']) == canonical_json(updated['board'])


def test_external_write_blocks_stale_action(saved):
    controller = DraftController(*saved)
    view = selected(controller)
    submit(*saved, 'pick_confirmed', 'external', 0, 1, '01', 'demo-1')
    with pytest.raises(RejectedDisplay, match='stale'):
        controller.acknowledge(controller.session_id, view['display_id'])
    assert DraftBridge(controller).board(controller.session_id, {'team': 'FA', 'position': None})['code'] == 'invalid'
    assert events(saved[0]) == 1


def test_instance_lock_survives_second_launch_and_clears_after_process_death(saved):
    path = saved[0]
    script = 'from draftcompass.app.instance import workspace_instance; import sys; ' \
             'from pathlib import Path; lock=workspace_instance(Path(sys.argv[1])); lock.__enter__(); print("locked", flush=True); sys.stdin.readline()'
    process = subprocess.Popen([sys.executable, '-c', script, str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert process.stdout.readline() == 'locked\n'
        with pytest.raises(DataError, match='already open'):
            with workspace_instance(path):
                pytest.fail('A second instance acquired the workspace')
    finally:
        process.kill()
        process.communicate(timeout=10)
    with workspace_instance(path) as reopened:
        assert reopened == path.resolve()


def test_native_framing_rejects_unknown_names_and_malformed_arguments():
    allowed = {'board': 3, 'acknowledge': 2}
    assert parse_web_message('["acknowledge",["s","display"],1]', allowed) == ('acknowledge', ['s', 'display'], 1)
    for invalid in ('["_pywebviewAlert",[],2]', '["acknowledge",{},1]', '["acknowledge",[1],1]',
                    '["board",[],true]', '{"name":"acknowledge"}', 'x' * 4097):
        assert parse_web_message(invalid, allowed) is None


def test_browser_keyboard_confirms_through_real_controller(assets, saved):
    playwright = pytest.importorskip('playwright.sync_api')
    controller = DraftController(*saved)
    bridge = DraftBridge(controller)
    procedures = {method.__name__: method for method in bridge.methods()}
    initial = controller.board(controller.session_id, ALL)
    template = (assets / 'desktop.html').read_text(encoding='utf-8')
    html = render_desktop(template, controller.session_id, initial)
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=os.environ.get('DRAFTCOMPASS_TEST_CHROMIUM'))
        page = browser.new_page(offline=True, viewport={'width': 960, 'height': 600})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.expose_function('dispatchLocal', lambda packet: {'id': packet[2], 'response': procedures[packet[0]](*packet[1])})
        page.evaluate('''() => {
            const transport = new EventTarget();
            transport.postMessage = async (packet) => transport.dispatchEvent(new MessageEvent('message', {data: await dispatchLocal(packet)}));
            window.chrome ??= {};
            window.chrome.webview = transport;
        }''')
        page.set_content(html)
        page.evaluate('''() => chrome.webview.dispatchEvent(new MessageEvent('message', {data:{ready:true}}))''')
        playwright.expect(page.locator('.player-row')).to_have_count(8)
        page.locator('#ranking-position').select_option('wr')
        playwright.expect(page.locator('.player-row')).to_have_count(3)
        playwright.expect(page.locator('.empty-slot')).to_have_count(2)
        page.locator('#ranking-position').select_option('all')
        playwright.expect(page.locator('.player-row')).to_have_count(8)
        first = page.locator('.player-row').first
        first.focus()
        first.press('ArrowDown')
        page.keyboard.press('Enter')
        review = page.get_by_role('button', name='Confirm Sample Runner B · pick 1')
        playwright.expect(review).to_be_enabled()
        assert events(saved[0]) == 0
        review.press('Enter')
        playwright.expect(page.get_by_role('dialog')).to_be_visible()
        page.get_by_role('button', name='Record Sample Runner B at pick 1 for Sample Team 01').press('Enter')
        playwright.expect(page.locator('#pick-number')).to_have_text('2')
        playwright.expect(page.locator('.player-row')).to_have_count(7)
        assert events(saved[0]) == 1 and not errors
        browser.close()
