"""Compare local evidence after practice. Caller and desktop never communicate live."""

import json

from draftcompass.app.caller import practice_inputs
from draftcompass.app.controller import InvalidRequest
from draftcompass.data.inputs import data_directory
from draftcompass.draft.replay import draft_context, draft_events
from draftcompass.league.workspace import workspace


def check(ok, message):
    if not ok:
        raise InvalidRequest(message)


def room_history(cfg, log):
    check(all(log[key] == cfg[key] for key in ('version', 'run', 'pack', 'league')), 'Wrong caller file or draft.')
    events = log['events']
    check(events[0]['kind'] == 'start' and events[-1]['kind'] == 'end', 'Save the log after the draft ends.')
    mock = log['mock']
    kinds = [e['kind'] for e in events]
    check(mock in (1, 2) and kinds.count('start') == kinds.count('end') == 1, 'Invalid mock.')
    check(10000 <= events[0]['pace'] <= 30000 and 'voiceError' not in kinds, 'Check pace and local voice.')
    if mock == 1:
        check(events[0]['mode'] == 'speech' and kinds.count('pause') == kinds.count('resume') == 1
              and 'close' not in kinds and any(e.get('other') for e in events), 'Mock 1 needs speech, a break and Other.')
    else:
        check(events[0]['mode'] in ('speech', 'reader') and kinds.count('close') == 1
              and kinds.count('correct') == kinds.count('undo') == 1
              and 'pause' not in kinds and 'resume' not in kinds, 'Incomplete Mock 2 conditions.')
    picks, changes, turns = [], [], []
    pool = {p['uid'] for p in cfg['players']}
    last = start = events[0]['at']
    pending = paused = False
    close = None
    for e in events:
        kind, at = e['kind'], e['at']
        check(type(at) is int and at >= last, 'Invalid caller clock.')
        last = at
        if kind in ('repeat', 'start', 'end'):
            continue
        if kind == 'close':
            close = at
            continue
        if kind in ('pause', 'resume'):
            check(paused == (kind == 'resume'), 'Invalid break.')
            paused = not paused
            continue
        n = e['n']
        team = cfg['order'][n-1]
        check(not paused and 1 <= n <= len(cfg['order']), 'Unexpected pick during break or outside order.')
        if kind == 'turn':
            check(not pending and team == cfg['mine'] and n == len(picks)+1, 'Incorrect turn owner.')
            pending = True
            continue
        uid = e['uid']
        check(e['team'] == team and (team == cfg['mine']) == (kind == 'mine') == pending,
              f'Incorrect owner or turn at pick {n}.')
        if kind == 'mine':
            turns.append((tuple(picks), start, at))
            pending = False
        if kind in ('undo', 'correct'):
            check(n == len(picks) and (picks[-1][1] == uid) == (kind == 'undo'), 'Invalid changed call.')
            pool.add(picks.pop()[1])
        else:
            check(kind in ('mine', 'pick') and n == len(picks)+1, 'Missing or extra call.')
        if kind != 'undo':
            check(uid in pool, f'Unavailable player at pick {n}.')
            picks.append((team, uid))
            pool.remove(uid)
        changes.append((at, tuple(picks)))
        start = at
    check(not pending and len(picks) == len(cfg['order']), 'Incomplete draft.')
    return changes, turns, close


def desktop_history(db, draft, pack, samples):
    clicks = [s for s in samples if s['stage'] == 'click']
    by_id = {c['id']: c for c in clicks}
    states = [()]
    times = {}
    with draft_context(db, draft, pack) as (_, board):
        for row in draft_events(db, draft):
            click = by_id.get(row['submission_id'])
            check(click and click['seq'] == row['seq'] and click['kind'] == {
                'pick_confirmed': 'confirm', 'pick_corrected': 'correct', 'pick_undone': 'undo'
            }[row['event_type']], 'Missing or inconsistent Record timing.')
            board.apply(dict(row))
            states.append(tuple((p['team_id'], p['player_uid']) for p in board.snapshot()['picks']))
            times[row['seq']] = click['start']
    ready, durations = [], {}
    for s in samples:
        if s['stage'] != 'ready':
            continue
        seq = s['seq']
        check(0 <= seq < len(states) and 0 <= s['paint'] <= s['ready'], 'Invalid board timing.')
        if s['kind'] != 'open':
            click = by_id[s['id']]
            check(all(s[k] == click[k] for k in ('seq', 'kind', 'start', 'session')), 'Timing sample mismatch.')
            check(db.execute('SELECT submission_id FROM draft_event WHERE draft_id=? AND seq=?',
                             (draft, seq)).fetchone()[0] == s['id'], 'Wrong submission.')
            durations[s['id']] = s['paint']
        display = db.execute('SELECT after_seq FROM recommendation_shown WHERE draft_id=? AND shown_id=?',
                             (draft, s['display'])).fetchone()
        check(display and (display[0] or 0) == seq, 'Unverified displayed board.')
        ready.append((s['start'] + s['ready'], states[seq], s['kind'] == 'open', seq))
    check(ready and ready[0][2] and ready[0][3] == 0, 'Missing initial board.')
    check(ready[-1][3] == len(states)-1, 'Missing final board acknowledgment.')
    check(all(a[0] <= b[0] and a[3] <= b[3] for a, b in zip(ready, ready[1:])), 'Out-of-order app evidence.')
    # Keep failed or unfinished clicks in the denominator. Retries have one click ID.
    elapsed = [durations.get(c['id'], float('inf')) for c in clicks]
    return ready, times, elapsed


def measure(cfg, log, ready, times, elapsed):
    room, turns, close = room_history(cfg, log)
    check(room[-1][1] == ready[-1][1], 'The final picks, teams or players differ.')
    timeline = [(at, 1, picks, False) for at, picks in room]
    timeline.extend((at, 0, picks, opened) for at, picks, opened, _ in ready)
    called = shown = ()
    lag = 0
    resumed = False
    caught = None
    for at, caller, picks, opened in sorted(timeline, key=lambda item: item[:2]):
        if caller:
            called = picks
        else:
            shown = picks
        if close is not None and at >= close and caught is None:
            resumed |= opened
            if resumed and shown == called:
                caught = at
            continue
        prefix = 0
        for a, b in zip(called, shown):
            if a != b:
                break
            prefix += 1
        lag = max(lag, len(called)-prefix)
    check(close is None or caught is not None, 'No matching board after the forced close.')
    check(all(b[3] - a[3] in (0, 1) for a, b in zip(ready, ready[1:])), 'Missing input-ready evidence.')
    delays = []
    previous_click = None
    for before, start, end in turns:
        n = len(before)+1
        # Rob first records, then reports to the caller. Match effective histories,
        # allowing a skipped wrong call or a correction with different sequence IDs.
        seq = next((seq for at, state, _, seq in ready if state == room[-1][1][:n]
                    and seq in times and times[seq] <= end), None)
        check(seq is not None, f'No matching Record for turn {n}.')
        if before and before[-1][0] == cfg['mine']:
            check(previous_click is not None, 'Missing previous turn.')
            start = previous_click
        previous_click = times[seq]
        exempt = close is not None and close <= start < min(caught, close+120000)
        candidates = [at for at, state, _, i in ready if state == before and i < seq and at <= times[seq]]
        check(candidates, f'No matching input-ready board for turn {n}.')
        if exempt:
            candidates = [at for at in candidates if at >= close]
            check(candidates, f'No resumed board for turn {n}.')
        delay = max(0, min(candidates)-start)
        delays.append((n, delay, exempt))
    check(len(elapsed) >= 100, 'Need 100 real Record clicks.')
    p95 = sorted(elapsed[:100])[94]
    late = [n for n, delay, exempt in delays if delay > 15000 and not exempt]
    excluded = [f'{n} ({delay} ms)' for n, delay, exempt in delays if exempt]
    recovery = None if close is None else caught-close
    speed = 'over limit' if p95 == float('inf') else f'{p95} ms'
    passed = not late and lag <= 2 and (recovery is None or recovery <= 120000) and (log['mock'] != 1 or p95 < 1000)
    return (f'Automatic checks {"passed" if passed else "failed"} · {len(room[-1][1])} picks match · '
            f'p95 {speed} · max lag {lag} · late turns {late or "none"} · exempt turns {excluded or "none"} · '
            f'catch-up {str(recovery) + " ms" if recovery is not None else "n/a"}. '
            'Confirm conditions, no blocking issues and draft-day confidence separately.')


def check_log(path, draft, pack, file):
    cfg = practice_inputs(path, draft, pack)
    try:
        log = json.loads(file.read_bytes())
        timing = data_directory() / 'timing' / (cfg['run'] + '.jsonl')
        samples = [json.loads(line) for line in timing.read_text(encoding='utf-8').splitlines()]
        check(all(s['run'] == cfg['run'] for s in samples), 'Wrong timing log.')
        with workspace(path) as db:
            db.execute('BEGIN')
            history = desktop_history(db, draft, pack, samples)
        check(log['run'] == cfg['run'], 'Wrong practice draft.')
        if log['events'][-1]['kind'] != 'end':
            elapsed = history[2]
            check(len(elapsed) >= 24, 'Record at least 24 practice picks for the early timing check.')
            early = sorted(elapsed[:24])[22]
            speed = 'over limit' if early == float('inf') else f'{early} ms'
            return f'First 24 practice clicks · p95 {speed}. Early warning only. Save a complete log for mock checks.'
        return measure(cfg, log, *history)
    except InvalidRequest:
        raise
    except (TypeError, ValueError, KeyError, IndexError, AttributeError, RecursionError, FileNotFoundError) as exc:
        raise InvalidRequest('Missing or invalid caller or app timing log.') from exc
