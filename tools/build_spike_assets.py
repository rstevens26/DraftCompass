"""Build the offline shell and fictional launch data for the Windows spike."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

from draftcompass.data.inputs import availability_digest
from draftcompass.data.mapping import PLAYER_STATS, TEAM_STATS
from draftcompass.data.pack import canonical_digest, initialize_schema
from draftcompass.data.registry import TEAMS
from draftcompass.draft.replay import new_draft
from draftcompass.league.config import import_config

ROOT = Path(__file__).resolve().parents[1]
POSITIONS = ("QB", "RB", "WR", "TE", "DST", "K")
SOURCE_HASH = "0" * 64
STAMP = "2026-08-21T00:00:00Z"
PAYLOAD = '<script id="draft-data" type="application/json">DRAFTCOMPASS_PAYLOAD</script>'
CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"


def remove_between(text, start, end, replacement=""):
    first = text.index(start)
    last = text.index(end, first + len(start))
    return text[:first] + replacement + text[last:]


def build_shell(design):
    # Keep the approved markup, CSS, filters, row navigation and stats renderer.
    # Drop the mockup's sample state and simulated pick writer wholesale.
    markup, script = design.split('<script id="player-pool"', 1)
    script = script.split('<script>\n', 1)[1]
    markup = markup.replace('<head>', f'<head>\n<meta http-equiv="Content-Security-Policy" content="{CSP}">', 1)
    markup = markup.replace('Central Maine FFL · 2026 NFL draft', '')
    markup = markup.replace('<small>PICK</small>01', '<small>PICK</small><span id="pick-number"></span>')
    markup = markup.replace('<h1>Phins Up</h1>', '<h1></h1>').replace('Round 1 · 12-team snake', '')
    markup = markup.replace('<dd>24, 25</dd>', '<dd id="next-owned-picks"></dd>').replace('<dd>22</dd>', '<dd id="picks-before-turn"></dd>')
    markup = markup.replace('Self Sealing Stem Bolts', '').replace('Pick 02', '')
    markup = markup.replace('Ranked by ADP (archived August 2026)', '')
    markup = markup.replace('<option value="dst">Defense / ST</option>', '<option value="dst">Defense / ST</option>\n                <option value="k">Kicker</option>')
    markup = markup.replace('Nothing is recorded until you confirm.', 'Read-only preview')
    markup = remove_between(markup, '      <section class="lookahead"', '      <section class="roster"')
    markup = markup.replace('0 of 18 active', '').replace('12 starters · 6 bench · 4 separate IR spots', '')
    markup = markup.replace('No picks have been recorded. No positional runs yet.', '')
    markup = remove_between(markup, '  <footer>', '</main>', '  <footer>DraftCompass · Read-only Windows preview</footer>\n')

    script = script[script.index('const teamFilter'):]
    script = script.replace('let recordedRank = null;\n', '')
    script = remove_between(script, '  const authored =', '  return row;',
                            '  reason.textContent = `Market rank ${player.rank} by ADP`;\n')
    script = script.replace('"2025 regular season"', '`${data.statsSeason} regular season`')
    script = script.replace('"No 2025 regular-season games"', '`No ${data.statsSeason} regular-season games`')
    script = script.replace('"2025 team defense"', '`${data.statsSeason} team defense`')
    script = remove_between(script, '  confirmPick.disabled =', '\n}\n\nfunction setActiveRow', '''  if (selectedRow) {
    const player = playerFor(selectedRow);
    renderStats(selectedRow);
    pickDetails.textContent = `${player.name} · Market rank ${player.rank} · ADP ${player.adp}`;
  }
  selectionLabel.textContent = selectedRow ? `Selected: ${playerFor(selectedRow).name}` : "Select a player";
  confirmHint.textContent = clearedMessage || "Read-only preview";
'''.rstrip('\n'))
    script = script.replace('const confirmPick = document.querySelector("#confirm-pick");\n', '')
    script = script.replace('player.rank !== recordedRank && matchesTeam', 'matchesTeam')
    script = remove_between(script, 'confirmPick.addEventListener', 'clearFilters.addEventListener')
    script = script.replace('filterPlayers();\n\nfunction sizePlayerList', 'fillDraftHeader();\nfilterPlayers();\n\nfunction sizePlayerList')
    startup = (Path(__file__).with_name('spike_header.js')).read_text(encoding='utf-8')
    return markup + PAYLOAD + '\n<script>\n' + startup + '\n' + script


def build_desktop_shell(pilot):
    markup = pilot.split(PAYLOAD, 1)[0]
    markup = markup.replace('<main>', '''<section id="draft-start" hidden aria-labelledby="start-title">
  <h1 id="start-title" tabindex="-1">Drafts</h1>
  <div class="start-actions">
    <button id="start-workspace" class="control" type="button">Open workspace…</button>
    <button id="start-pack" class="control" type="button">Choose data pack…</button>
    <button id="start-refresh" class="control" type="button">Refresh</button>
  </div>
  <p id="start-status" role="status"></p>
  <section aria-labelledby="resume-title">
    <h2 id="resume-title">Resume a draft</h2>
    <ul id="start-drafts"></ul>
  </section>
  <form id="new-draft" aria-labelledby="new-draft-title">
    <h2 id="new-draft-title">Start a draft</h2>
    <label for="start-league">League configuration</label>
    <select class="control" id="start-league" required></select>
    <label for="start-pack-id">Data pack</label>
    <select class="control" id="start-pack-id" required></select>
    <label for="start-kind">Draft type</label>
    <select class="control" id="start-kind">
      <option value="practice">Practice</option><option value="live">Live</option>
    </select>
    <button id="start-new" class="control primary" type="submit">Start draft</button>
  </form>
  <details>
    <summary>Import a league or build a pack</summary>
    <p>Run these commands in your DraftCompass Python environment. Then return here and choose Refresh.</p>
    <pre>python -m draftcompass.league import-config "C:\\DraftCompass-data\\league.json"</pre>
    <pre>python -m draftcompass.data build --manifest "C:\\DraftCompass-data\\selection.json"</pre>
  </details>
</section>
<main id="desktop-main">
  <button id="return-to-drafts" class="control" type="button" hidden>Drafts</button>''', 1)
    markup = markup.replace('Why consider</th>', 'Availability at your next pick</th>')
    markup = markup.replace('Read-only preview</small>', 'Choose a player to review the pick.</small>')
    markup = markup.replace('DraftCompass · Read-only Windows preview', 'DraftCompass')
    markup = markup.replace('      </header>\n      <div class="player-board">', '''        <section class="pick-entry" aria-label="Pick entry">
          <label for="entry-query">Search players</label>
          <input id="entry-query" class="control" type="search" role="combobox" aria-autocomplete="list"
                 aria-expanded="false" aria-controls="entry-matches" autocomplete="off">
          <details id="entry-facets">
            <summary>Search filters</summary>
            <label for="entry-team">Search team</label><select id="entry-team"></select>
            <label for="entry-position">Search position</label><select id="entry-position"></select>
          </details>
          <p id="entry-context" class="muted" role="status"></p>
          <button id="cancel-correction" class="control" type="button" hidden>Cancel correction</button>
          <p id="entry-result" class="muted" role="status"></p>
          <ul id="entry-matches" role="listbox" aria-label="Matching players" hidden></ul>
        </section>
      </header>
      <div class="player-board">''')
    markup = markup.replace('          <button class="control primary" id="confirm-pick"',
                            '          <button class="control" id="undo-pick" type="button" disabled>Undo last pick</button>\n'
                            '          <button class="control primary" id="confirm-pick"')
    markup = markup.replace('Pick someone not on this list (coming later)', 'Search every available player')
    markup = markup.replace('<tr class="other-player" id="other-player" tabindex="-1" aria-disabled="true">',
                            '<tr class="other-player" id="other-player">').replace('<strong>Other player…</strong>',
                            '<button id="other-entry" class="control" type="button">Other player…</button>')
    markup = markup.replace('  <footer>', '  <details id="pick-history"><summary>Pick history</summary><ol id="history-list"></ol></details>\n  <footer>', 1)
    markup = markup.replace('</head>', '''<style>
#draft-start { width: min(720px, calc(100% - 32px)); margin: 20px auto; }
#draft-start[hidden], #desktop-main[hidden], #return-to-drafts[hidden] { display: none; }
#draft-start section, #draft-start form, #draft-start details { margin-block: 18px; }
.start-actions, #new-draft { display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; }
#new-draft h2 { flex-basis: 100%; }
#draft-start pre { white-space: pre-wrap; overflow-wrap: anywhere; }
#start-drafts { padding-left: 20px; }
#start-drafts li { margin-block: 8px; }
#start-drafts button { margin-left: 8px; }
.pick-entry { padding: 8px 18px; display: flex; align-items: center; flex-wrap: wrap; gap: 6px 9px; }
.pick-entry label, #pick-history summary { font-weight: 650; }
#entry-query { min-width: 160px; flex: 1 1 190px; }
#entry-matches { flex: 1 0 100%; max-height: 160px; overflow: auto; list-style: none; margin: 0; padding: 0; }
#entry-matches li { padding: 4px 8px; cursor: pointer; }
#entry-matches li[aria-selected="true"] { background: var(--mint); outline: 1px solid var(--green); }
#history-list { max-height: 260px; overflow: auto; }
#history-list li { padding: 4px; }
#history-list button { margin-left: 8px; }
.pick-entry :disabled, #undo-pick:disabled, #history-list button:disabled, #other-entry:disabled, #clear-filters:disabled {
  opacity: .55; cursor: default;
}
</style></head>''')
    markup = markup.replace('</main>', '''  <dialog id="pick-dialog" aria-labelledby="pick-dialog-title">
    <h2 id="pick-dialog-title">Record pick</h2>
    <p id="pick-dialog-detail"></p>
    <button type="button" class="control" id="cancel-record" autofocus>Cancel</button>
    <button type="button" class="control primary" id="record-pick">Record pick</button>
  </dialog>
</main>''')
    behavior = Path(__file__).with_name('desktop_board.js').read_text(encoding='utf-8')
    startup = Path(__file__).with_name('start_page.js').read_text(encoding='utf-8')
    return markup + PAYLOAD + '\n<script>\n' + behavior + '\n' + startup + '\n</script>\n</body>\n</html>\n'


def synthetic_pack(path):
    sample = [
        ('Sample Runner A', 'RB', 'DET', '1.1'), ('Sample Runner B', 'RB', 'ATL', '2.0'),
        ('Sample Receiver A', 'WR', 'LAR', '3.4'), ('Sample Receiver B', 'WR', 'CIN', '4.5'),
        ('Sample Receiver C', 'WR', 'SEA', '5.6'), ('Sample Passer', 'QB', 'KC', '6.7'),
        ('Sample Tight End', 'TE', 'CHI', '8.9'), ('Sample Defense', 'DST', 'DEN', '10.3'),
    ]
    with closing(sqlite3.connect(path)) as conn:
        initialize_schema(conn)
        conn.executemany('INSERT INTO nfl_team VALUES (?, ?)', sorted(TEAMS.items()))
        conn.executemany("INSERT INTO stat_definition VALUES (?, ?, ?, ?, ?)", (
            (code, label, unit, int(code != 'pts_allowed'), entity)
            for mapping, entity in ((PLAYER_STATS, 'player'), (TEAM_STATS, 'team_defense'))
            for _, code, label, unit in mapping
        ))
        conn.execute("INSERT INTO source_file VALUES (?, 'synthetic', 'urn:draftcompass:synthetic', ?, 'Project demo', 0)", (SOURCE_HASH, STAMP))
        conn.execute("INSERT INTO stat_dataset VALUES ('demo-stats', 'synthetic', 2025, ?)", (SOURCE_HASH,))
        conn.execute("INSERT INTO adp_snapshot VALUES ('demo-adp', 'synthetic', NULL, 'ppr', 12, ?, NULL, NULL, NULL, ?)", (STAMP, SOURCE_HASH))
        evidence = {
            'snapshot_id': 'demo-adp', 'file_sha256': SOURCE_HASH, 'held_since': STAMP,
            'evidence_kind': 'fetched_by_draftcompass', 'evidence_ref': 'Synthetic demo', 'imported_at': STAMP,
        }
        conn.execute('INSERT INTO snapshot_availability VALUES (?, ?, ?, ?, ?, ?, ?)', (*evidence.values(), availability_digest(evidence)))
        for rank, (name, position, team, adp) in enumerate(sample, 1):
            uid = f'demo-{rank}'
            defense = position == 'DST'
            conn.execute('INSERT INTO player VALUES (?, ?, ?, ?, NULL, NULL, ?)', (uid, 'team_defense' if defense else 'player', name, position, team if defense else None))
            conn.execute("INSERT INTO adp_entry VALUES ('demo-adp', ?, ?, ?, NULL, NULL, NULL, NULL, NULL, ?, ?, ?)", (uid, rank, adp, name, team, position))
            if rank != 7:
                metric = {'RB': 'rush_yd', 'WR': 'rec_yd', 'QB': 'pass_yd', 'DST': 'def_sack'}[position]
                conn.executemany("INSERT INTO player_game_stat VALUES ('demo-stats', ?, ?, 2025, 'REG', ?, ?, 'DAL', ?, ?)", (
                    (uid, f'demo-week-{week}', week, team, metric, str((100 if not defense else 4) - rank + week))
                    for week in (16, 18)
                ))
        digest = canonical_digest(conn)
        conn.execute("INSERT INTO data_pack VALUES (?, ?, '1', 'demo', ?)", (f'dp-{digest[:12]}', digest, STAMP))
        conn.commit()


def build_assets(output):
    output.mkdir(parents=True, exist_ok=False)
    shell = build_shell((ROOT / 'design/pick-01.html').read_text(encoding='utf-8'))
    if shell.count(PAYLOAD) != 1 or '<a ' in shell or 'recordedRank' in shell or 'Phins Up' in shell:
        raise ValueError('The mockup changed. Recheck the packaged shell before shipping it.')
    (output / 'board.html').write_text(shell, encoding='utf-8')
    (output / 'desktop.html').write_text(build_desktop_shell(shell), encoding='utf-8')
    pack, workspace = output / 'demo-pack.sqlite', output / 'demo-workspace.sqlite'
    synthetic_pack(pack)
    order = [f'{i:02}' for i in range(1, 13)]
    config = import_config(workspace, {
        'league_id': 'demo-league', 'league_name': 'Sample Fantasy League', 'season': 2026,
        'rounds': 18, 'active_roster_size': 18, 'ir_slots': 4, 'starter_total': 12, 'offense_starter_total': 11,
        'draft_positions': list(POSITIONS), 'snake_order': order, 'scoring_rules': [],
        'teams': [{'team_id': team, 'name': f'Sample Team {team}', 'is_me': team == '01'} for team in order],
        'lineup': [{'position': position, 'min': 1 if position == 'DST' else 0, 'max': 1 if position == 'DST' else 4} for position in POSITIONS],
    })
    new_draft(workspace, config['version_id'], pack, kind='practice', draft_id='demo')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    build_assets(parser.parse_args().output)
