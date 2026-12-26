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
    check(10000 <= events[0]['pace'] <= 30000, 'Invalid pace.')
    picks, changes, turns = [], [], []
    pool = {p['uid'] for p in cfg['players']}
    last = start = events[0]['at']
    pending = paused = False
    close = None
    for e in events:
        kind, at = e['kind'], e['at']
        check(type(at) is int and at >= last, 'Invalid caller clock.')
        last = at
        if kind in ('repeat', 'start', 'end', 'hidden', 'visible', 'voiceError'):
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
            check(not pending and team == cfg['mine'] and n == len(picks)+1, f'Incorrect turn owner at pick {n}.')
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
            check(kind in ('mine', 'pick') and n == len(picks)+1, f'Missing or extra call at pick {len(picks)+1}.')
        if kind != 'undo':
            check(uid in pool, f'Unavailable player at pick {n}.')
            picks.append((team, uid))
            pool.remove(uid)
        changes.append((at, tuple(picks)))
        start = at
    check(not pending and len(picks) == len(cfg['order']), f'Incomplete draft at pick {len(picks)+1}.')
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
    check(all(a[0] <= b[0] and a[3] <= b[3] for a, b in zip(ready, ready[1:])), 'Out-of-order app evidence.')
    # Keep failed or unfinished clicks in the denominator. Retries have one click ID.
    elapsed = [durations.get(c['id'], float('inf')) for c in clicks]
    return ready, times, elapsed, states


def conditions(log):
    events = log['events']
    kinds = [e['kind'] for e in events]
    problems = []
    if 'voiceError' in kinds:
        problems.append('voice failure')
    if log['mock'] == 1:
        if events[0]['mode'] != 'speech':
            problems.append('speech missing')
        if kinds.count('pause') != 1 or kinds.count('resume') != 1 or 'close' in kinds:
            problems.append('break or close')
        if not any(e.get('other') for e in events):
            problems.append('Other missing')
    elif (events[0]['mode'] not in ('speech', 'reader') or kinds.count('close') != 1
          or kinds.count('correct') != 1 or kinds.count('undo') != 1 or 'pause' in kinds):
        problems.append('incomplete Mock 2')
    return problems


def pace_report(events):
    # A timer starts after the previous announcement finishes. Do not charge
    # speech duration, the planned break or time spent waiting for Rob.
    target = events[0]['pace']
    previous = None
    irregular, gaps = [], []
    slow_window = None
    for e in events:
        if e['kind'] in ('mine', 'resume'):
            previous = e['at']
        if e['kind'] in ('pick', 'correct', 'undo'):
            if previous is not None:
                gap = e.get('calledAt', e['at']) - previous
                if abs(gap-target) > 2000:
                    irregular.append(f"pick {e['n']} ({gap/1000:g}s)")
                gaps.append(gap)
                if len(gaps) >= 10 and slow_window is None:
                    total = sum(gaps[-10:])
                    if total > 10 * (target + 2000):
                        slow_window = f"10 gaps ending at pick {e['n']} averaged {total/10000:g}s"
            previous = e['at']
    return irregular, slow_window


def measure(cfg, log, ready, times, elapsed, states=None):
    room, turns, close = room_history(cfg, log)
    final = room[-1][1]
    committed = states[-1] if states is not None else ready[-1][1]
    if final != committed:
        difference = next((i for i, pair in enumerate(zip(final, committed), 1) if pair[0] != pair[1]),
                          min(len(final), len(committed))+1)
        raise InvalidRequest(f'First different team or player at pick {difference}.')
    problems = conditions(log)
    irregular, slow_window = pace_report(log['events'])
    if slow_window:
        problems.append(slow_window)
    hidden = sum(e['kind'] == 'hidden' for e in log['events'])
    seen = {seq for _, _, _, seq in ready}
    missing = sorted(({0} | set(times)) - seen)
    failed = [i for i, ms in enumerate(elapsed, 1) if ms == float('inf')]
    warnings = []
    if failed:
        warnings.append(f'failed clicks {failed}')
    if missing:
        warnings.append(f'missing ready sequences {missing}')
    if irregular:
        warnings.append(f'pace deviations {irregular}')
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
    delays, failed_turns = [], []
    previous_click = None
    histories = list(enumerate(states)) if states is not None else [(i, state) for _, state, _, i in ready]
    for before, start, end in turns:
        n = len(before)+1
        seq = next((i for i, state in histories if state == final[:n] and i in times), None)
        click = times.get(seq)
        if before and before[-1][0] == cfg['mine']:
            start = previous_click
        previous_click = click
        if click is None or start is None:
            failed_turns.append(f'{n} (missing click)')
            continue
        exempt = close is not None and close <= start < min(caught or close+120000, close+120000)
        if click > end:
            warnings.append(f'turn {n} (told caller before Record)')
        candidates = [at for at, state, _, i in ready if state == before and i < seq and at <= click
                      and (not exempt or at >= close)]
        if not candidates:
            if exempt:
                warnings.append(f'exempt turn {n} (missing ready board)')
            else:
                failed_turns.append(f'{n} (missing ready board)')
            continue
        delays.append((n, max(0, min(candidates)-start), exempt))
    p95 = sorted(elapsed[:100])[94] if len(elapsed) >= 100 else float('inf')
    late = [n for n, delay, exempt in delays if delay > 15000 and not exempt]
    excluded = [f'{n} ({delay} ms)' for n, delay, exempt in delays if exempt]
    if close is None:
        recovery = 'n/a'
    elif caught is None:
        recovery = 'failed to catch up'
        problems.append('no matching resumed board')
    else:
        recovery = f'{caught-close} ms'
        if caught-close > 120000:
            problems.append('recovery exceeded two minutes')
    speed = 'over limit' if p95 == float('inf') else f'{p95} ms'
    passed = (not (late or failed_turns or problems) and lag <= 2
              and (log['mock'] != 1 or p95 < 1000))
    return (f'Automatic checks {"passed" if passed else "failed"} · {len(final)} picks match · '
            f'p95 {speed} · '
            f'max lag {lag} · late turns {late or "none"} · exempt turns {excluded or "none"} · '
            f'failed turns {failed_turns or "none"} · catch-up {recovery} · '
            f'hidden {hidden} times · conditions {problems or "met"} · warnings {" · ".join(warnings) or "none"}. '
            'Confirm physical conditions, no blocking issues and draft-day confidence separately.')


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
