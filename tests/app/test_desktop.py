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


@pytest.fixture
def full_draft(assets, tmp_path, league_config):
    from draftcompass.data.pack import canonical_digest
    from draftcompass.draft.replay import new_draft
    from draftcompass.league.config import import_config

    pack = tmp_path / 'full-pack.sqlite'
    shutil.copyfile(assets / 'demo-pack.sqlite', pack)
    with closing(sqlite3.connect(pack)) as conn:
        for rank in range(9, 222):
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


def launch_board(browser, template, saved, messages, *, width=960, height=700, scale=1):
    page = browser.new_page(offline=True, viewport={'width': width, 'height': height}, device_scale_factor=scale)
    controller = DraftController(*saved)
    bridge = DraftBridge(controller)
    methods = {method.__name__: method for method in bridge.methods()}

    def dispatch(packet):
        result = methods[packet[0]](*packet[1])
        if packet[0] == 'board' and result['ok']:
            messages.append(result['value']['board'])
        return {'id': packet[2], 'response': result}

    page.expose_function('dispatchLocal', dispatch)
    page.evaluate('''() => {
        const transport = new EventTarget();
        transport.postMessage = async (packet) => transport.dispatchEvent(new MessageEvent('message', {data: await dispatchLocal(packet)}));
        window.chrome ??= {};
        window.chrome.webview = transport;
    }''')
    initial = controller.board(controller.session_id, ALL)
    messages.append(initial['board'])
    page.set_content(render_desktop(template, controller.session_id, initial))
    page.evaluate('''() => chrome.webview.dispatchEvent(new MessageEvent('message', {data:{ready:true}}))''')
    return page


@pytest.mark.parametrize(('width', 'scale'), [(960, 1), (768, 1.25), (640, 1.5)])
def test_compact_board_keeps_pick_actions_reachable(assets, full_draft, width, scale):
    playwright = pytest.importorskip('playwright.sync_api')
    template = (assets / 'desktop.html').read_text(encoding='utf-8')
    messages = []
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=os.environ.get('DRAFTCOMPASS_TEST_CHROMIUM'))
        page = launch_board(browser, template, full_draft, messages, width=width, height=600, scale=scale)
        page_errors = []
        page.on('pageerror', lambda error: page_errors.append(str(error)))
        expect = playwright.expect
        rows = page.locator('.player-row')
        search = page.get_by_role('combobox', name='Search players')
        expect(search).to_be_enabled()
        expect(page.locator('#ranking-position option[value="k"]')).to_have_count(0)
        page.locator('#ranking-team').focus()
        page.keyboard.press('Tab')
        expect(page.locator('#ranking-position')).to_be_focused()
        page.keyboard.press('Tab')
        expect(search).to_be_focused()
        page.keyboard.press('Tab')
        expect(page.locator('#entry-facets summary')).to_be_focused()
        page.keyboard.press('Tab')
        expect(rows.first).to_be_focused()
        page.keyboard.press('Enter')
        confirm = page.get_by_role('button', name='Confirm Sample Runner A · pick 1')
        expect(confirm).to_be_enabled()
        expect(page.get_by_role('region', name='Pick analysis')).to_contain_text('Sample Runner B')
        cost = page.locator('#pick-details > div').filter(has_text='Cost of waiting')
        expect(cost.locator('.evidence')).to_have_text('Likelihood')
        expect(cost).to_contain_text('Likely gone')
        selection = messages[-1]['selection']['player']
        assert selection['availability_evidence']['evidence_type'] == 'likelihood'
        assert canonical_json(messages[-1]) in displays(full_draft[0]).values()
        watchlist = page.locator('#watchlist li')
        expect(watchlist).to_have_count(5)
        assert [item['adp'] for item in messages[-1]['watchlist']] == sorted(
            (item['adp'] for item in messages[-1]['watchlist']), key=float)
        assert all(any(label in text for label in ('Toss-up', 'Likely there')) and '%' not in text
                   for text in watchlist.all_text_contents())
        contrast = page.locator('#ranking-position').evaluate('''select => {
          const style = getComputedStyle(select);
          const luminance = color => color.match(/\\d+/g).slice(0, 3).map(Number)
            .map(value => value / 255).map(value => value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4)
            .reduce((sum, value, index) => sum + value * [0.2126, 0.7152, 0.0722][index], 0);
          return (luminance(style.backgroundColor) + 0.05) / (luminance(style.borderTopColor) + 0.05);
        }''')
        assert contrast >= 3
        if width > 640:
            geometry = page.evaluate('''() => {
              const bounds = (selector) => document.querySelector(selector).getBoundingClientRect();
                  const firstThree = Array.from(document.querySelectorAll('.player-row')).slice(0, 3);
                  return { rows: firstThree.map(row => [row.getBoundingClientRect().top, row.getBoundingClientRect().bottom]),
                tableHeader: bounds('.rankings-table thead').bottom, listBottom: bounds('.table-wrap').bottom,
                analysisBottom: bounds('.selection-detail').bottom, confirmBottom: bounds('#confirm-pick').bottom,
                entryBottom: bounds('#entry-query').bottom, viewport: innerHeight };
            }''')
            assert all(geometry['tableHeader'] - 1 <= top and bottom <= geometry['listBottom']
                       for top, bottom in geometry['rows']), geometry
            assert max(geometry['analysisBottom'], geometry['confirmBottom'], geometry['entryBottom']) <= geometry['viewport'], geometry
        page.keyboard.press('Tab')
        expect(page.get_by_role('button', name='Other player…')).to_be_focused()
        page.keyboard.press('Tab')
        expect(confirm).to_be_focused()
        assert not page_errors
        browser.close()


def pick_record(page, playwright):
    review = page.locator('#confirm-pick')
    playwright.expect(review).to_be_enabled()
    review.press('Enter')
    playwright.expect(page.locator('#pick-dialog')).to_be_visible()
    page.locator('#record-pick').press('Enter')


def choose_search(page, playwright, value):
    search = page.get_by_role('combobox', name='Search players')
    playwright.expect(search).to_be_enabled()
    search.focus()
    search.press('ControlOrMeta+a')
    search.press_sequentially(value)
    playwright.expect(page.get_by_role('option', name=value, exact=False)).to_have_count(1)
    search.press('Enter')


def test_full_traded_draft_keyboard_search_other_correction_undo_and_restart(assets, full_draft, league_config):
    playwright = pytest.importorskip('playwright.sync_api')
    from draftcompass.league.config import normalize_config

    order = normalize_config(league_config)['order']
    template = (assets / 'desktop.html').read_text(encoding='utf-8')
    starting = set(show_draft(*full_draft)['available'])
    expected = {}
    messages = []
    errors = []
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=os.environ.get('DRAFTCOMPASS_TEST_CHROMIUM'))
        page = launch_board(browser, template, full_draft, messages)
        page.on('pageerror', lambda error: errors.append(str(error)))
        for slot in order:
            pick = slot['overall_pick']
            owner = slot['current_team_id']
            playwright.expect(page.locator('#pick-number')).to_have_text(str(pick))
            playwright.expect(page.locator('#player-rows')).to_have_attribute('aria-busy', 'false')
            if pick == 1:
                choose_search(page, playwright, 'Sample Runner A')
                uid = 'demo-1'
            elif pick == 16:
                page.locator('#ranking-team').select_option('chi')
                playwright.expect(page.locator('.empty-slot')).to_have_count(5)
                page.get_by_role('button', name='Other player…').press('Enter')
                choose_search(page, playwright, 'Unranked Fixture Prospect')
                uid = 'fixture-221'
            else:
                row = page.locator('.player-row').first
                uid = row.get_attribute('data-uid')
                if pick == 214:
                    assert len(show_draft(*full_draft)['rosters']['04']) == 18
                    choose_search(page, playwright, row.locator('.player').inner_text())
                else:
                    row.press('Enter')
            pick_record(page, playwright)
            expected[pick] = (owner, uid)
            playwright.expect(page.locator('#drafted-count')).to_have_text(str(pick))
            if pick == 16:
                page.locator('#ranking-team').select_option('all')
                playwright.expect(page.locator('.player-row').first).to_be_visible()
            if pick == 2:
                undo = page.get_by_role('button', name='Undo last pick')
                playwright.expect(undo).to_be_enabled()
                undo.press('Enter')
                page.locator('#record-pick').press('Enter')
                playwright.expect(page.locator('#pick-number')).to_have_text('2')
                row = page.locator('.player-row').first
                assert row.get_attribute('data-uid') == uid
                row.press('Enter')
                pick_record(page, playwright)
                playwright.expect(page.locator('#pick-number')).to_have_text('3')
            if pick == 10:
                playwright.expect(page.locator('#player-rows')).to_have_attribute('aria-busy', 'false')
                history = page.locator('#pick-history')
                history.locator('summary').press('Enter')
                playwright.expect(history).to_have_js_property('open', True)
                correct = page.get_by_role('button', name='Correct pick 1', exact=True)
                playwright.expect(correct).to_be_enabled()
                correct.press('Enter')
                playwright.expect(page.locator('#entry-matches')).to_be_visible()
                playwright.expect(page.locator('#entry-context')).to_contain_text('Correcting pick 1')
                choose_search(page, playwright, 'Fixture Player 220')
                pick_record(page, playwright)
                expected[1] = (order[0]['current_team_id'], 'fixture-220')
                playwright.expect(page.locator('#entry-context')).to_have_text('')
                playoff = page.locator('#pick-history summary')
                playoff.press('Enter')
            if pick == 108:
                frame = canonical_json(messages[-1])
                page.close()
                page = launch_board(browser, template, full_draft, messages)
                page.on('pageerror', lambda error: errors.append(str(error)))
                playwright.expect(page.locator('#pick-number')).to_have_text('109')
                assert canonical_json(messages[-1]) == frame
            replay = show_draft(*full_draft)
            assert [(event['overall_pick'], event['team_id'], event['player_uid']) for event in replay['picks']] == [
                (index, *target) for index, target in expected.items()
            ]
            assert replay['rosters'] == {team: [player for selected_team, player in expected.values() if selected_team == team]
                                         for team in league_config['snake_order']}
            assert set(replay['available']) == starting - {player for _, player in expected.values()}
        playwright.expect(page.locator('#turn-state')).to_have_text('Draft complete')
        playwright.expect(page.locator('.lookahead')).to_be_hidden()
        assert messages[-1]['watchlist'] == []
        assert len(expected) == 216 and events(full_draft[0]) == 219 and not errors
        browser.close()


def test_correction_search_and_undo_after_the_last_pick(assets, tmp_path, league_config):
    from draftcompass.draft.replay import new_draft
    from draftcompass.league.config import import_config

    path = tmp_path / 'solo.sqlite'
    pack = assets / 'demo-pack.sqlite'
    league_config.update(teams=[{'team_id': '04', 'name': 'Solo team', 'is_me': True}], snake_order=['04'], rounds=1, trades=[])
    version = import_config(path, league_config)['version_id']
    new_draft(path, version, pack, draft_id='solo')
    submit(path, 'solo', pack, 'pick_confirmed', 'last-pick', 0, 1, '04', 'demo-1')
    controller = DraftController(path, 'solo', pack)
    session = controller.session_id
    completed = controller.board(session, ALL)
    assert controller.search(session, completed['display_id'], '', ALL)['total'] == 0
    results = controller.search(session, completed['display_id'], 'Sample Runner B', ALL, 1)
    assert [player['player_uid'] for player in results['matches']] == ['demo-2']
    target = controller.board(session, {'team': 'CIN', 'position': 'WR'}, 'demo-2', {'target_seq': 1})
    assert target['board']['correction_target']['player_uid'] == 'demo-1'
    controller.acknowledge(session, target['display_id'])
    assert controller.correct(session, target['display_id'], 'replacement', 1, 1, '04', 'demo-2', 1)['seq'] == 2
    latest = controller.board(session, ALL)
    controller.acknowledge(session, latest['display_id'])
    assert controller.undo(session, latest['display_id'], 'undo', 2, 1, '04', 2)['seq'] == 3
    assert show_draft(path, 'solo', pack)['next_pick'] == {'overall_pick': 1, 'team_id': '04'}


def test_history_action_is_disabled_during_display_acknowledgment(assets, saved):
    playwright = pytest.importorskip('playwright.sync_api')
    submit(*saved, 'pick_confirmed', 'first', 0, 1, '01', 'demo-1')
    template = (assets / 'desktop.html').read_text(encoding='utf-8')
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=os.environ.get('DRAFTCOMPASS_TEST_CHROMIUM'))
        page = launch_board(browser, template, saved, [])
        page.locator('#pick-history summary').press('Enter')
        correct = page.get_by_role('button', name='Correct pick 1', exact=True)
        playwright.expect(correct).to_be_enabled()
        page.evaluate('''() => {
            window.realDesktopPostMessage = chrome.webview.postMessage;
            chrome.webview.postMessage = async (packet) => {
                if (packet[0] === 'acknowledge') {
                    document.documentElement.dataset.testAckBlocked = 'true';
                    await new Promise((resolve) => { window.releaseBlockedAcknowledgment = resolve; });
                }
                return realDesktopPostMessage(packet);
            };
        }''')
        page.locator('.player-row').first.press('Enter')
        playwright.expect(page.locator('html')).to_have_attribute('data-test-ack-blocked', 'true')
        playwright.expect(correct).to_be_disabled()
        playwright.expect(page.locator('#undo-pick')).to_be_disabled()
        playwright.expect(page.locator('#player-rows')).to_have_attribute('aria-busy', 'true')
        playwright.expect(page.locator('#confirm-hint')).to_have_text('Updating the draft board…')
        assert events(saved[0]) == 1
        page.evaluate('''() => {
            chrome.webview.postMessage = realDesktopPostMessage;
            releaseBlockedAcknowledgment();
        }''')
        playwright.expect(correct).to_be_enabled()
        correct.press('Enter')
        playwright.expect(page.locator('#entry-context')).to_contain_text('Correcting pick 1')
        assert events(saved[0]) == 1
        browser.close()


def test_confirm_refresh_does_not_steal_focus_from_history(assets, saved):
    playwright = pytest.importorskip('playwright.sync_api')
    template = (assets / 'desktop.html').read_text(encoding='utf-8')
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=os.environ.get('DRAFTCOMPASS_TEST_CHROMIUM'))
        page = launch_board(browser, template, saved, [])
        playwright.expect(page.locator('#player-rows')).to_have_attribute('aria-busy', 'false')
        page.locator('.player-row').first.press('Enter')
        playwright.expect(page.locator('#confirm-pick')).to_be_enabled()
        page.evaluate('''() => {
            window.realDesktopPostMessage = chrome.webview.postMessage;
            chrome.webview.postMessage = async (packet) => {
                if (packet[0] === 'acknowledge') {
                    document.documentElement.dataset.testAckBlocked = 'true';
                    await new Promise((resolve) => { window.releaseBlockedAcknowledgment = resolve; });
                }
                return realDesktopPostMessage(packet);
            };
        }''')
        pick_record(page, playwright)
        playwright.expect(page.locator('html')).to_have_attribute('data-test-ack-blocked', 'true')
        history = page.locator('#pick-history summary')
        history.focus()
        page.evaluate('''() => {
            chrome.webview.postMessage = realDesktopPostMessage;
            releaseBlockedAcknowledgment();
        }''')
        playwright.expect(page.locator('#player-rows')).to_have_attribute('aria-busy', 'false')
        playwright.expect(history).to_be_focused()
        history.press('Enter')
        playwright.expect(page.get_by_role('button', name='Correct pick 1')).to_be_enabled()
        assert events(saved[0]) == 1
        browser.close()
