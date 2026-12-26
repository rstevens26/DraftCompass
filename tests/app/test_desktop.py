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
        transport.postMessage = async (packet) => {
          const data = await dispatchLocal(packet);
          if (packet[0] === "timing" && packet[1][1].stage === "ready" && data.response.ok) {
            document.body.dataset.readySeq = packet[1][1].seq;
          }
          transport.dispatchEvent(new MessageEvent("message", {data}));
        };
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


def check_export_league(path, config):
    expected = ('mfl-9000', 'Fictional Moonbeam League')
    assert (config['league_id'], config['league_name']) == expected
    # Check the snapshot itself before copying anything to the upload folder.
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        assert db.execute('SELECT league_id, name FROM league').fetchall() == [expected]
        assert db.execute('SELECT league_id, league_name FROM league_config_version').fetchall() == [expected]


def test_export_rejects_unexpected_league_name(full_draft, league_config):
    path, _, _ = full_draft
    check_export_league(path, league_config)
    with pytest.raises(AssertionError):
        check_export_league(path, dict(league_config, league_name='Unexpected League'))
    with closing(sqlite3.connect(path)) as db:
        db.execute("UPDATE league SET name = 'Unexpected League'")
        db.commit()
    with pytest.raises(AssertionError):
        check_export_league(path, league_config)


def test_full_traded_draft_keyboard_search_other_correction_undo_and_restart(assets, full_draft, league_config, tmp_path, request):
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
                playwright.expect(page.locator('body')).to_have_attribute('data-ready-seq', '111')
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
        expect_ready = page.locator('#player-rows')
        playwright.expect(expect_ready).to_have_attribute('aria-busy', 'false')
        playwright.expect(page.locator('body')).to_have_attribute('data-ready-seq', '219')
        log, = (tmp_path / 'app-data' / 'timing').glob('*.jsonl')
        samples = [json.loads(line) for line in log.read_text().splitlines()]
        opens = [r for r in samples if r['kind'] == 'open']
        assert [r['seq'] for r in opens] == [0, 111]
        clicks = [r for r in samples if r['stage'] == 'click']
        finished = [r for r in samples if r['stage'] == 'ready' and r['kind'] != 'open']
        assert [r['seq'] for r in finished] == list(range(1, 220))
        assert [r['id'] for r in clicks] == [r['id'] for r in finished]
        assert all(r['ready'] >= r['paint'] >= 0 for r in opens + finished)
        assert {r['kind'] for r in clicks} == {'confirm', 'undo', 'correct'}
        assert 'Fixture Player' not in log.read_text() and 'Franchise' not in log.read_text()
        p95 = sorted(r['paint'] for r in finished[:100])[94]
        reporter = request.config.pluginmanager.get_plugin('terminalreporter')
        if reporter:
            reporter.write_line(f'300 synthetic players, first 100 Record clicks, p95 {p95} ms (regression only)')
        browser.close()

    from draftcompass.app.backup import back_up, restore
    original = back_up(full_draft[0], {replay['pack_id']: full_draft[2]}, tmp_path)
    # Only the isolated synthetic browser fixture can feed the Windows transfer.
    if os.environ.get('DRAFTCOMPASS_EXPORT_FICTIONAL') == '1':
        from pathlib import Path

        check_export_league(original / 'workspace.sqlite', league_config)
        assert all(team['name'].startswith('Fictional Franchise ') for team in league_config['teams'])
        assert full_draft[0].parent == full_draft[2].parent == tmp_path
        assert all(uid.startswith(('demo-', 'fixture-')) for uid in starting)
        destination = Path(os.environ['RUNNER_TEMP']) / 'fictional-draft-96'
        shutil.copytree(original, destination)
    moved = tmp_path / 'offline' / 'copy'
    shutil.copytree(original, moved)
    full_draft[0].unlink()
    full_draft[2].unlink()
    copy = restore(moved, tmp_path)
    restored_pack, = (copy / 'packs').iterdir()
    assert show_draft(copy / 'workspace.sqlite', full_draft[1], restored_pack) == replay
    assert displays(copy / 'workspace.sqlite') == displays(moved / 'workspace.sqlite')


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


@pytest.mark.parametrize('change', ['replace', 'edit', 'remove'])
def test_private_copy_and_resume_checks(saved, tmp_path, change, assets, monkeypatch):
    from draftcompass.data import pack
    path = tmp_path / 'active.sqlite'
    shutil.copyfile(saved[2], path)
    calls = []
    original_digest = pack.canonical_digest

    def counted(conn):
        calls.append(conn.execute('PRAGMA database_list').fetchone()[2])
        return original_digest(conn)

    monkeypatch.setattr(pack, 'canonical_digest', counted)
    with closing(DraftController(*saved[:2], path)) as controller:
        with pytest.raises(sqlite3.OperationalError):
            controller._pack.db.execute('DELETE FROM player')
        if change == 'replace':
            alternate = tmp_path / 'replacement.sqlite'
            shutil.copyfile(assets / 'sample-practice-pack.sqlite', alternate)
            alternate.replace(path)
        elif change == 'edit':
            with closing(sqlite3.connect(path)) as db:
                db.execute('DELETE FROM snapshot_availability')
                db.commit()
        else:
            path.unlink()
        view = selected(controller)
        controller.acknowledge(controller.session_id, view['display_id'])
        assert confirm(controller, view)['seq'] == 1
        assert selected(controller)['board']['after_seq'] == 1
        assert calls == ['']
    with pytest.raises(InvalidRequest):
        selected(controller)
    with pytest.raises((DataError, sqlite3.Error)):
        with closing(DraftController(*saved[:2], path)) as resumed:
            selected(resumed)
    with pytest.raises(DataError):
        show_draft(*saved[:2], path)
    assert events(saved[0]) == 1


def test_replacement_at_snapshot_boundary_and_corrupt_copy(saved, assets, tmp_path, monkeypatch):
    from draftcompass.data import pack
    source = tmp_path / 'source.sqlite'
    shutil.copyfile(saved[2], source)
    verify = pack.verify_pack

    def replace_at_verification(db, path, expected):
        # The source handle is closed, but the copied bytes have not yet been verified.
        shutil.copyfile(assets / 'sample-practice-pack.sqlite', path)
        return verify(db, path, expected)

    monkeypatch.setattr(pack, 'verify_pack', replace_at_verification)
    with closing(DraftController(*saved[:2], source)) as controller:
        assert selected(controller)['board']['player_matches'] == 8
    with pytest.raises(DataError, match='pin'):
        with closing(DraftController(*saved[:2], source)) as controller:
            selected(controller)
    shutil.copyfile(saved[2], source)
    with closing(sqlite3.connect(source)) as db:
        db.execute('DELETE FROM player')
        db.commit()
    with pytest.raises(DataError, match='digest'):
        DraftController(*saved[:2], source)


def test_killed_after_commit_before_bridge_reply(saved):
    script = """
from pathlib import Path
from draftcompass.app.controller import DraftController
from draftcompass.app.instance import workspace_instance
import sys
with workspace_instance(Path(sys.argv[1])) as path:
    c = DraftController(path, 'demo', Path(sys.argv[2]))
    view = c.board(c.session_id, {'team': None, 'position': None}, 'demo-2')
    c.acknowledge(c.session_id, view['display_id'])
    c.confirm(c.session_id, view['display_id'], 'lost', 0, 1, '01', 'demo-2')
    print('committed', flush=True)
    sys.stdin.readline()
"""
    proc = subprocess.Popen([sys.executable, '-c', script, saved[0], saved[2]],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert proc.stdout.readline() == 'committed\n'
    finally:
        proc.kill()
        proc.communicate(timeout=10)
    with workspace_instance(saved[0]), closing(DraftController(*saved)) as resumed:
        view = resumed.board(resumed.session_id, ALL)
        assert view['board']['after_seq'] == 1
        assert submit(saved[0], saved[1], resumed._pack, 'pick_confirmed', 'lost',
                      0, 1, '01', 'demo-2')['retried']
        assert events(saved[0]) == 1


def test_pack_changed_during_copy_reads_only_original_transaction(saved, tmp_path, monkeypatch):
    from draftcompass.data.pack import PackSnapshot
    path = tmp_path / 'wal.sqlite'
    shutil.copyfile(saved[2], path)
    connect = sqlite3.connect
    with closing(connect(path)) as writer:
        assert writer.execute('PRAGMA journal_mode=WAL').fetchone()[0] == 'wal'
        changed = []

        class InterleavedReader(sqlite3.Connection):
            def backup(self, target):
                def replace_contents(status, remaining, total):
                    if remaining and not changed:
                        writer.execute('DELETE FROM player')
                        writer.commit()
                        changed.append(True)
                super().backup(target, pages=1, progress=replace_contents)

        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, 'connect', lambda *a, **k: connect(*a, **k, factory=InterleavedReader))
            with closing(PackSnapshot(path)) as snapshot:
                assert changed and snapshot.db.execute('SELECT count(*) FROM player').fetchone()[0] == 8
        with pytest.raises(DataError, match='digest'):
            PackSnapshot(path)


def test_timing_rejects_unrelated_display_and_private_fields(saved, tmp_path):
    with closing(DraftController(*saved)) as controller:
        view = selected(controller)
        sid = controller.session_id
        bridge = DraftBridge(controller)
        sample = dict(id=sid, stage='ready', kind='open', seq=0, display=view['display_id'],
                      start=1000, paint=22, ready=31, retries=0)
        assert not bridge.timing(sid, sample)['ok']
        controller.acknowledge(sid, view['display_id'])
        for change in [dict(seq=1), dict(display='a' * 32), dict(player='Sample Runner A'),
                       dict(ready=5), dict(id='private')]:
            assert not bridge.timing(sid, {**sample, **change})['ok']
        assert not (tmp_path / 'app-data' / 'timing').exists()
        assert bridge.timing(sid, sample)['ok']


def test_backup_several_pins_and_concurrent_pick(full_draft, assets, tmp_path, monkeypatch):
    from draftcompass.app import backup
    from draftcompass.draft.replay import new_draft

    path, draft, pack = full_draft
    state = show_draft(*full_draft)
    other = assets / 'demo-pack.sqlite'
    pin = new_draft(path, state['version_id'], other, draft_id='another')['pack_id']
    sources = {pin: other, state['pack_id']: pack}
    original = backup.snapshot

    def concurrent(db, target):
        original(db, target)
        if target.name == 'workspace.sqlite':
            submit(path, draft, pack, 'pick_confirmed', 'first', 0, 1, state['next_pick']['team_id'], 'demo-1')

    monkeypatch.setattr(backup, 'snapshot', concurrent)
    folder = backup.back_up(path, sources, tmp_path)
    assert events(path) == 1
    assert len(list((folder / 'packs').iterdir())) == 2
    first = backup.restore(folder, tmp_path)
    second = backup.restore(folder, tmp_path)
    assert first != second and events(first / 'workspace.sqlite') == events(second / 'workspace.sqlite') == 0
    for name in (draft, 'another'):
        before = state if name == draft else show_draft(path, name, other)
        assert show_draft(first / 'workspace.sqlite', name, first / 'packs' / f"datapack-{before['pack_id']}.sqlite") == before


@pytest.mark.parametrize('damage', ['missing', 'pack', 'workspace', 'manifest', 'extra', 'replay'])
def test_damaged_restore_never_publishes(saved, tmp_path, damage):
    from draftcompass.app import backup

    dest = tmp_path / 'dest'
    dest.mkdir()
    pin = show_draft(*saved)['pack_id']
    folder = backup.back_up(saved[0], {pin: saved[2]}, tmp_path)
    pack, = (folder / 'packs').iterdir()
    if damage == 'missing':
        pack.unlink()
    elif damage == 'pack':
        pack.write_bytes(b'changed')
    elif damage == 'workspace':
        (folder / backup.WORKSPACE).write_bytes(b'incomplete')
    elif damage == 'extra':
        (folder / 'workspace.sqlite-wal').touch()
    else:
        file = folder / backup.MANIFEST
        data = json.loads(file.read_bytes())
        data['drafts']['demo']['displays'] = 'incorrect'
        file.write_bytes(backup.encode(data))
        if damage == 'replay':
            (folder / 'manifest.sha256').write_text(backup.hash_file(file))
    with pytest.raises(DataError):
        backup.restore(folder, dest)
    assert not list(dest.iterdir())


def test_interrupted_before_publication(saved, tmp_path, monkeypatch):
    from draftcompass.app import backup

    dest = tmp_path / 'dest'
    dest.mkdir()
    pins = {show_draft(*saved)['pack_id']: saved[2]}
    folder = backup.back_up(saved[0], pins, tmp_path)

    def interrupt(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr(backup, 'inspect_copy', interrupt)
    with pytest.raises(KeyboardInterrupt):
        backup.back_up(saved[0], pins, dest)
    with pytest.raises(KeyboardInterrupt):
        backup.restore(folder, dest)
    assert not list(dest.iterdir())


def test_restore_cross_version_checks_and_windows_metadata(saved, tmp_path, monkeypatch):
    from draftcompass.app import backup

    pins = {show_draft(*saved)['pack_id']: saved[2]}
    folder = backup.back_up(saved[0], pins, tmp_path)
    (folder / 'desktop.ini').touch()
    (folder / 'packs' / 'Thumbs.db').touch()
    assert backup.restore(folder, tmp_path).is_dir()
    original = DraftController.board
    version_change = False

    def evolved(*args, **kwargs):
        view = original(*args, **kwargs)
        view['board']['future_field'] = True
        if version_change:
            view['board']['board_version'] += 1
        return view

    monkeypatch.setattr(DraftController, 'board', evolved)
    with pytest.raises(DataError):
        backup.restore(folder, tmp_path)
    version_change = True
    notices = []
    restored = backup.restore(folder, tmp_path, notices=notices)
    assert restored.is_dir() and 'Board comparison skipped' in notices[0]
    assert not (restored / 'desktop.ini').exists()
    file = folder / backup.MANIFEST
    data = json.loads(file.read_bytes())
    data['drafts']['demo']['state'] = '0'*64
    file.write_bytes(backup.encode(data))
    (folder / 'manifest.sha256').write_text(backup.hash_file(file))
    with pytest.raises(DataError):
        backup.restore(folder, tmp_path)
