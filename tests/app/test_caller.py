from contextlib import closing
from copy import deepcopy
import json
import os

import pytest

from draftcompass.app.caller import create_page, practice_inputs
from draftcompass.app.controller import InvalidRequest
from draftcompass.app.mock_check import measure, room_history
from draftcompass.app.start import StartBridge
from draftcompass.data.pack import PackSnapshot
from draftcompass.draft.replay import submit


@pytest.fixture
def inputs(full_draft):
    path, draft, file = full_draft
    with closing(PackSnapshot(file)) as pack:
        return practice_inputs(path, draft, pack)


def test_caller_is_local_and_only_for_empty_practice(assets, tmp_path, full_draft):
    path, draft, file = full_draft
    with closing(StartBridge(path, caller_template=assets / 'caller.html')) as bridge:
        bridge.bind_picker(lambda: file, lambda: tmp_path)
        startup = bridge.startup_id
        catalog = bridge.choose_pack(startup)['value']['catalog_id']
        assert not bridge.caller(startup, 'stale', draft, 1, 1)['ok']
        assert not bridge.caller(startup, catalog, draft, 1, -1)['ok']
        assert bridge.caller(startup, catalog, draft, 1, 99)['ok']
        page, = tmp_path.glob('DraftCompass-caller-*.html')
        assert 'CALLER_DATA' not in page.read_text(encoding='utf-8')
        submit(path, draft, file, 'pick_confirmed', 'id', 0, 1, '01', 'demo-1')
        assert not bridge.caller(startup, catalog, draft, 1, 99)['ok']


# Browser-only virtual time. No DraftCompass bridge, process or network.
STUB = """
window.now = 1000000; window.scheduled = new Map(); let counter = 0; window.spoken = [];
Date.now = () => now;
window.setTimeout = (f, delay) => {scheduled.set(++counter, [f, delay]); return counter};
window.clearTimeout = id => scheduled.delete(id);
const voicesForTest = [{localService:false, voiceURI:"cloud", name:"online"}];
if (LOCAL) voicesForTest.push({localService:true, voiceURI:"disk", name:"offline"});
Object.defineProperty(window, "speechSynthesis", {value:{
  getVoices: () => voicesForTest, addEventListener: () => {},
  speak: line => {
    if (line.voice?.localService !== true) throw Error("Online voice");
    spoken.push(line.text);
    now += 1000;
    line.onend();
  }
}});
window.SpeechSynthesisUtterance = class {constructor(text) {this.text=text}};
"""
PLAY = """
() => {
  if (get("voice").options.length > 1) {
    get("voice").value="disk";
    get("test").click();
    get("heard").checked=true;
  } else if (trouble) {
    get("start").click();
    if (running) throw Error("Missing reader");
    get("reader").checked=true;
  }
  get("start").click();
  if (!running) throw Error(get("status").textContent);
  let guard = 500;
  while (running && --guard) {
    if (!get("turn").hidden) {
      now += 5000;
      get("player").selectedIndex=0;
      get("tell").click();
      continue;
    }
    if (picks.length===42 && !events.some(e => ["pause","close"].includes(e.kind))) {
      if (trouble) get("close").click();
      else {get("pause").click(); now+=80000; get("pause").click();}
    }
    if (picks.length===8) {
      if (voice && trouble && get("call").textContent.includes("Pick 8")) throw Error("Leaked text");
      get("repeat").click();
      if (!get("call").textContent.includes("Pick 8")) throw Error("Missing repeat");
    }
    const [id, [f, delay]] = [...scheduled][0];
    scheduled.delete(id);
    now+=delay;
    f();
  }
  return {events, mock:cfg.mock, seed:cfg.seed, version:cfg.version, run:cfg.run, pack:cfg.pack, league:cfg.league};
}
"""


def simulate(browser, full_draft, assets, tmp_path, mock, seed, local):
    path, draft, file = full_draft
    with closing(PackSnapshot(file)) as pack:
        name = create_page(assets / 'caller.html', path, draft, pack, tmp_path, mock, seed)
    page = browser.new_page(offline=True)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.add_init_script(STUB.replace('LOCAL', 'true' if local else 'false'))
    page.goto((tmp_path / name).as_uri())
    assert 'online' not in page.locator('#voice').inner_text()
    result = page.evaluate(PLAY)
    assert not errors and result['events'][-1]['kind'] == 'end'
    assert bool(page.evaluate('spoken.length')) == local
    page.close()
    return result


def matching_evidence(cfg, log):
    changes, turns, close = room_history(cfg, log)
    ready = [(log['events'][0]['at']-100, (), True, 0)]
    times = {}
    for i, (at, state) in enumerate(changes, 1):
        mine = state and state[-1][0] == cfg['mine'] and len(state) > len(ready[-1][1])
        times[i] = at-1000 if mine else at+200
        ready.append((times[i]+100, state, False, i))
    if close:
        index = next(i for i, r in enumerate(ready) if r[0] > close)
        at, state, _, seq = ready[index]
        ready[index] = (at+2000, state, True, seq)
    return ready, times, [100]*len(changes)


@pytest.mark.parametrize('mock,local', [(1, True), (2, True), (2, False), (1, False)])
def test_offline_caller(full_draft, inputs, assets, tmp_path, mock, local):
    playwright = pytest.importorskip('playwright.sync_api')
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=os.environ.get('DRAFTCOMPASS_TEST_CHROMIUM'))
        def play(seed):
            return simulate(browser, full_draft, assets, tmp_path, mock, seed, local)
        log = play(41)
        assert log == play(41)
        assert [e.get('uid') for e in play(79)['events']] != [e.get('uid') for e in log['events']]
        browser.close()
    if not local and mock == 1:
        assert 'speech missing' in measure(inputs, log, *matching_evidence(inputs, log))
        return
    changes, turns, close = room_history(inputs, log)
    assert len(changes[-1][1]) == len(set(uid for team, uid in changes[-1][1])) == 216
    assert changes[-1][1][3][0] == '09' and changes[-1][1][15][0] == '04'
    assert len(turns) == 18
    evidence = matching_evidence(inputs, log)
    assert 'checks passed' in measure(inputs, log, *evidence)
    for damage in ('swap', 'missing', 'extra'):
        bad = deepcopy(log)
        events = bad['events']
        if damage == 'swap':
            events[1]['uid'], events[2]['uid'] = events[2]['uid'], events[1]['uid']
        elif damage == 'missing':
            events.pop(1)
        else:
            events.insert(1, events[1])
        with pytest.raises(InvalidRequest):
            measure(inputs, bad, *evidence)


def timed_calls(cfg):
    log = {k: cfg[k] for k in ('version', 'run', 'pack', 'league')}
    calls = [{'kind': 'start', 'at': 1000, 'mode': 'speech', 'pace': 20000}]
    for n, team in enumerate(cfg['order'], 1):
        mine = team == cfg['mine']
        if mine:
            calls.append(dict(kind='turn', n=n, at=calls[-1]['at']))
        calls.append(dict(kind='mine' if mine else 'pick', at=n*20000, n=n,
                          uid=cfg['players'][n-1]['uid'], team=team, other=n == 10))
    calls.extend([dict(kind=k, at=calls[-1]['at']+i) for i, k in enumerate(('pause', 'resume', 'end'))])
    return dict(log, mock=1, seed=13, events=calls)


def test_turn_clock_uses_first_board_previous_click_and_ack(inputs):
    inputs['order'][:2] = [inputs['mine']]*2
    log = timed_calls(inputs)
    ready, times, elapsed = matching_evidence(inputs, log)
    ready[0] = (16000, *ready[0][1:])
    ready[1] = (times[1]+15000, *ready[1][1:])
    assert 'checks passed' in measure(inputs, log, ready, times, elapsed)
    ready[0] = (16001, *ready[0][1:])
    ready[1] = (times[1]+15001, *ready[1][1:])
    log['events'].insert(2, dict(kind='repeat', at=14000))
    assert 'late turns [1, 2]' in measure(inputs, log, ready, times, elapsed)


def test_lag_and_first_hundred_include_failures(inputs):
    log = timed_calls(inputs)
    ready, times, elapsed = matching_evidence(inputs, log)
    elapsed[:5] = [float('inf')]*5
    elapsed[100] = 2000
    assert 'checks passed' in measure(inputs, log, ready, times, elapsed)
    elapsed[5] = 1000
    assert 'checks failed' in measure(inputs, log, ready, times, elapsed)
    for i in range(1, 4):
        ready[i] = (60000+i, *ready[i][1:])
    assert 'max lag 3' in measure(inputs, log, ready, times, elapsed)


def test_recovery_stops_at_first_matching_board(inputs):
    log = timed_calls(inputs)
    log['mock'] = 2
    calls = log['events']
    del calls[-3:-1]
    calls.insert(1, dict(kind='close', at=1500))
    calls.insert(3, dict(calls[2], kind='correct', uid=inputs['players'][-1]['uid'], at=21000))
    calls.insert(4, dict(calls[3], kind='undo', at=22000))
    calls.insert(5, dict(calls[2], at=23000))
    ready, times, elapsed = matching_evidence(inputs, log)
    # Skip the mistaken pick and take-back in the desktop history.
    del ready[1:4]
    times = {i-3: t for i, t in times.items() if i > 3}
    ready = [(at, state, i == 1 or i == 0, i) for i, (at, state, _, _) in enumerate(ready)]
    for i in range(1, 7):
        ready[i] = (121494+i, *ready[i][1:])
    # A saved pick can lose its ready receipt when the desktop is killed.
    elapsed[1] = float('inf')
    del ready[2]
    result = measure(inputs, log, ready, times, elapsed)
    assert 'checks passed' in result and 'catch-up 120000 ms' in result
    assert 'missing ready sequences [2]' in result
    ready[5] = (121501, *ready[5][1:])
    assert 'checks failed' in measure(inputs, log, ready, times, elapsed)


def test_partial_timing_and_real_pace_do_not_hide_the_other_measures(inputs):
    log = timed_calls(inputs)
    ready, times, elapsed = matching_evidence(inputs, log)
    del ready[3]
    elapsed[2] = float('inf')
    turn = inputs['order'].index(inputs['mine']) + 1
    times[turn] = turn*20000+1500
    result = measure(inputs, log, ready, times, elapsed)
    assert 'checks passed' in result and 'warnings' in result
    assert 'failed clicks [3]' in result and 'missing ready sequences [3]' in result
    assert f'{turn} (told caller before Record)' in result
    assert 'p95 100 ms' in result and 'max lag' in result and 'catch-up' in result
    for event in log['events'][2:]:
        event['at'] += 40000
    log['events'].insert(2, dict(kind='hidden', at=21000))
    result = measure(inputs, log, ready, times, elapsed)
    assert 'checks failed' in result and 'pick 2 (60s)' in result and 'hidden 1 times' in result
    assert '10 gaps ending at pick 11 averaged 24s' in result


def test_missing_ready_board_before_own_turn_still_fails(inputs):
    log = timed_calls(inputs)
    ready, times, elapsed = matching_evidence(inputs, log)
    turn = inputs['order'].index(inputs['mine']) + 1
    states = [row[1] for row in ready]
    del ready[turn-1]
    elapsed[turn-2] = float('inf')
    result = measure(inputs, log, ready, times, elapsed, states)
    assert 'checks failed' in result and f'{turn} (missing ready board)' in result
    assert 'p95 100 ms' in result and 'max lag 1' in result


@pytest.mark.parametrize('gap,count,passes', [
    (22100, 1, True), (22100, 9, True), (22000, 10, True),
    (22100, 10, False), (17900, 10, True),
])
def test_rolling_pace_requires_ten_gaps_averaging_over_limit(inputs, gap, count, passes):
    log = timed_calls(inputs)
    # Begin at pick 3 so the first ten-gap window passes even in the failing case.
    offset = 0
    for event in log['events']:
        if event['kind'] == 'pick' and 3 <= event['n'] < 3 + count:
            offset += gap - 20000
        event['at'] += offset
    result = measure(inputs, log, *matching_evidence(inputs, log))
    assert ('checks passed' if passes else 'checks failed') in result
    if gap == 22100:
        assert 'warnings' in result and 'pick 3 (22.1s)' in result
    if not passes:
        assert '10 gaps ending at pick 12 averaged 22.1s' in result


def test_caller_keeps_previous_log_on_reload(full_draft, assets, tmp_path):
    playwright = pytest.importorskip('playwright.sync_api')
    path, draft, file = full_draft
    with closing(PackSnapshot(file)) as pack:
        name = create_page(assets / 'caller.html', path, draft, pack, tmp_path, 1, 42)
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=os.environ.get('DRAFTCOMPASS_TEST_CHROMIUM'))
        page = browser.new_page(offline=True)
        page.goto((tmp_path / name).as_uri())
        page.locator('#start').click()
        page.evaluate("""() => {
            Object.defineProperty(document, "hidden", {value:true});
            document.dispatchEvent(new Event("visibilitychange"));
        }""")
        assert 'was hidden' in page.locator('#status').inner_text()
        assert page.evaluate('!window.dispatchEvent(new Event("beforeunload", {cancelable:true}))')
        page.on('dialog', lambda dialog: dialog.accept())
        page.reload()
        with page.expect_download() as saved:
            page.locator('#recover').click()
        data = json.loads(saved.value.path().read_bytes())
        assert [e['kind'] for e in data['events']] == ['start', 'pick', 'hidden']
        browser.close()
