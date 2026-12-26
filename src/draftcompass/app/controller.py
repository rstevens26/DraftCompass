"""Own one desktop draft session and validate the board-to-write boundary."""

from collections import OrderedDict
from dataclasses import dataclass
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
from threading import RLock
from uuid import uuid4

from draftcompass.advise import advise, canonical_json, record_display
from draftcompass.advise.board import RANKED_LIMIT
from draftcompass.advise.record import RejectedDisplay
from draftcompass.app.timing import write_sample
from draftcompass.data.inputs import DataError, MissingInput
from draftcompass.data.registry import POSITIONS, TEAMS, normalized_name
from draftcompass.data.pack import PackSnapshot
from draftcompass.draft.replay import RejectedPick, draft_row, submit
from draftcompass.league.workspace import workspace as open_workspace


class InvalidRequest(DataError):
    """An invalid request from the local desktop page."""


@dataclass
class Display:
    token: str
    payload: str
    entry_pool: list
    acknowledged: bool = False


def string_argument(value, name, *, optional=False, limit=128):
    if value is None and optional:
        return None
    if not isinstance(value, str) or not value.strip() or len(value) > limit or any(ord(char) < 32 for char in value):
        raise InvalidRequest(f'Invalid {name}.')
    return value


def number_argument(value, name, minimum):
    if type(value) is not int or not minimum <= value <= 2**31 - 1:
        raise InvalidRequest(f'Invalid {name}.')
    return value


def checked_filters(filters):
    if not isinstance(filters, dict) or filters.keys() != {'team', 'position'}:
        raise InvalidRequest('Invalid filters.')
    for name, codes in (("team", TEAMS), ("position", POSITIONS)):
        value = string_argument(filters[name], name, optional=True, limit=8)
        if value is not None and value not in codes:
            raise InvalidRequest(f'Unknown {name} filter.')
    return filters


POSITION_NAMES = {
    'QB': 'quarterback', 'RB': 'running back', 'WR': 'wide receiver',
    'TE': 'tight end', 'DST': 'defense special teams', 'K': 'kicker',
}


def next_pick_watchlist(players, next_pick):
    if next_pick is None:
        return []
    matches = [player for player in players if player['availability_label'] in ('Toss-up', 'Likely there')]
    matches.sort(key=lambda player: (Decimal(player['adp']), player['adp_rank']))
    return [{key: player[key] for key in ('player_uid', 'name', 'position', 'adp', 'availability_label')}
            for player in matches[:RANKED_LIMIT]]


def correction_request(entry):
    if entry is None:
        return False, None
    if not isinstance(entry, dict) or entry.keys() != {'target_seq'}:
        raise InvalidRequest('Invalid pick entry context.')
    target = entry['target_seq']
    return True, number_argument(target, 'target event sequence', 1) if target is not None else None


def matching_pick(history, target):
    return next((pick for pick in history if pick['seq'] == target), None)


class DraftController:
    def __init__(self, workspace, draft_id, pack):
        self._workspace = Path(workspace).resolve()
        self._draft_id = string_argument(draft_id, 'draft ID')
        self._owns_pack = not isinstance(pack, PackSnapshot)
        if self._owns_pack and not Path(pack).is_file():
            with open_workspace(self._workspace) as db:
                pin = draft_row(db, self._draft_id)
            raise MissingInput(f"Draft {draft_id} needs data pack {pin['pack_id']}. Restore it from backup or the raw cache")
        self._pack = PackSnapshot(Path(pack)) if self._owns_pack else pack
        self.session_id = uuid4().hex
        self._closed = False
        self._gate = RLock()
        self._display = None
        self._submissions = OrderedDict()

    def close(self):
        if self._owns_pack:
            self._pack.close()
        self._display = None
        self._submissions.clear()
        self._closed = True

    def _require_session(self, session_id):
        if self._closed or session_id != self.session_id:
            raise InvalidRequest('This draft session is no longer active.')

    def board(self, session_id, filters, selected_uid=None, entry=None):
        self._require_session(session_id)
        filters = checked_filters(filters)
        selected_uid = string_argument(selected_uid, 'player ID', optional=True)
        from_search, target = correction_request(entry)
        with self._gate:
            result = advise(self._workspace, self._draft_id, self._pack, **filters, selected=selected_uid,
                            desktop=True, entry=from_search)
            entry_pool = result.pop('entry_pool')
            correction = matching_pick(result['pick_history'], target) if target is not None else None
            if target is not None and correction is None:
                raise RejectedPick('stale')
            result['correction_target'] = correction
            rows = result.pop('ranked_all')
            filtered = any(filters.values())
            visible_rows = rows[:RANKED_LIMIT] if filtered else rows
            visible_uids = {player['player_uid'] for player in visible_rows}
            if from_search:
                actionable = bool(correction or result['on_clock_remaining'] > 0)
                selection_visible = actionable and any(player['player_uid'] == selected_uid for player in entry_pool)
            else:
                selection_visible = selected_uid in visible_uids
            if selected_uid is not None and not selection_visible:
                result['selection'] = None
                result['selected_stats'] = None
            slots = [*visible_rows]
            if filtered:
                slots.extend([None] * (RANKED_LIMIT - len(slots)))
            owner = result['owner_roster']
            upcoming = result['next_owned_pick']
            on_clock = result['on_clock']
            result.update(display_slots=slots, player_matches=len(rows),
                          watchlist=next_pick_watchlist(entry_pool, upcoming),
                          picks_before_turn=upcoming - on_clock['overall_pick'] - 1 if upcoming is not None else None)
            # Only the rendered candidate subset belongs in this audit. Phase D's
            # unranked pool is used by Other independently of the displayed list.
            result.pop('unranked')
            result.pop('unranked_count')
            result['owner_is_on_clock'] = bool(on_clock and on_clock['team_id'] == owner['team_id'])
            payload = canonical_json(result)
            if self._display is None or self._display.payload != payload:
                self._display = Display(uuid4().hex, payload, entry_pool)
            return {'display_id': self._display.token, 'board': result}

    def timing(self, session_id, sample):
        self._require_session(session_id)
        if isinstance(sample, dict) and sample.get('stage') == 'ready':
            display = self._current_display(sample.get('display'))
            if not display.acknowledged or json.loads(display.payload)['after_seq'] != sample.get('seq'):
                raise RejectedDisplay('stale')
        write_sample(self._draft_id, session_id, sample)

    def _current_display(self, display_id):
        token = string_argument(display_id, 'display ID')
        if self._display is None or self._display.token != token:
            raise RejectedDisplay('stale')
        return self._display

    def acknowledge(self, session_id, display_id):
        self._require_session(session_id)
        with self._gate:
            display = self._current_display(display_id)
            result = record_display(self._workspace, json.loads(display.payload), display.token)
            display.acknowledged = True
            return result

    def search(self, session_id, display_id, query, facets, target=None):
        self._require_session(session_id)
        if not isinstance(query, str) or len(query) > 96 or any(ord(char) < 32 for char in query):
            raise InvalidRequest('Invalid player search.')
        if not isinstance(facets, dict) or facets.keys() != {'team', 'position'}:
            raise InvalidRequest('Invalid search facets.')
        team, position = facets['team'], facets['position']
        normalized = checked_filters({'team': None if team == 'unknown' else team, 'position': position})
        target = number_argument(target, 'target event sequence', 1) if target is not None else None
        words = normalized_name(query).split()
        with self._gate:
            display = self._current_display(display_id)
            data = json.loads(display.payload)
            if target is not None and matching_pick(data['pick_history'], target) is None:
                raise RejectedPick('stale')
            if target is None and not data['on_clock_remaining']:
                return {'matches': [], 'total': 0}
            players = [player for player in display.entry_pool if matches_search(player, words, team, normalized['position'])]
            players.sort(key=lambda player: (Decimal(player['adp']) if player['adp'] is not None else Decimal('Infinity'),
                                             player['name'].casefold(), player['player_uid']))
            return {'matches': players[:30], 'total': len(players)}

    def confirm(self, session_id, display_id, submission_id, expected_seq, pick, team, player):
        return self._mutate('pick_confirmed', session_id, display_id, submission_id, expected_seq, pick, team, player)

    def undo(self, session_id, display_id, submission_id, expected_seq, pick, team, target):
        return self._mutate('pick_undone', session_id, display_id, submission_id, expected_seq, pick, team, None, target)

    def correct(self, session_id, display_id, submission_id, expected_seq, pick, team, player, target):
        return self._mutate('pick_corrected', session_id, display_id, submission_id, expected_seq, pick, team, player, target)

    def _mutate(self, kind, session_id, display_id, submission_id, expected_seq, pick, team, player, target=None):
        self._require_session(session_id)
        display_id = string_argument(display_id, 'display ID')
        submission_id = string_argument(submission_id, 'submission ID')
        expected_seq = number_argument(expected_seq, 'event sequence', 0)
        pick = number_argument(pick, 'overall pick', 1)
        team = string_argument(team, 'team ID')
        player = string_argument(player, 'player ID', optional=kind == 'pick_undone')
        if kind != 'pick_confirmed':
            target = number_argument(target, 'target event sequence', 1)
        request = kind, display_id, expected_seq, pick, team, player, target
        with self._gate:
            prior = self._submissions.get(submission_id)
            if prior:
                previous_request, result = prior
                if request != previous_request:
                    raise RejectedPick('conflict')
                return {**result, 'retried': True}
            display = self._current_display(display_id)
            data = json.loads(display.payload)
            if data['after_seq'] != expected_seq:
                raise RejectedPick('stale')
            self._validate_action(data, kind, pick, team, player, target)
            if not display.acknowledged:
                raise InvalidRequest('Wait for the selected board to appear before recording the action.')
            result = submit(self._workspace, self._draft_id, self._pack, kind, submission_id, expected_seq,
                            pick, team, player, target)
            self._submissions[submission_id] = (request, result)
            if len(self._submissions) > 32:
                self._submissions.popitem(last=False)
            return result

    def _validate_action(self, data, kind, pick, team, player, target):
        correction = data['correction_target']
        if kind == 'pick_undone':
            anchor = data['pick_history'][-1] if data['pick_history'] else None
            if anchor is None or anchor['seq'] != target:
                raise RejectedPick('stale')
        elif kind == 'pick_corrected':
            anchor = correction
            if anchor is None or anchor['seq'] != target:
                raise RejectedPick('stale')
        else:
            if correction is not None:
                raise InvalidRequest('Close the correction before recording a new pick.')
            anchor = data['on_clock']
        if anchor is None or (anchor['overall_pick'], anchor['team_id']) != (pick, team):
            raise RejectedPick('stale')
        picked = data['selection']
        if kind != 'pick_undone' and (picked is None or picked['status'] != 'selected' or picked['player']['player_uid'] != player):
            raise InvalidRequest('Choose a player on the current board first.')


def matches_search(player, words, team, position):
    club = player['nfl_team']
    if team == 'unknown' and club is not None or team not in (None, 'unknown', club):
        return False
    player_position = player['position']
    if position is not None and position != player_position:
        return False
    team_text = f'{club} {TEAMS[club]}' if club else 'team unknown'
    description = normalized_name(f'{player["name"]} {player_position} {POSITION_NAMES[player_position]} {team_text}')
    return all(word in description for word in words)


class DraftBridge:
    """Explicit callables for the pinned local webview and the browser test adapter."""

    def __init__(self, controller):
        self._controller = controller

    def close(self):
        if self._controller is not None:
            self._controller.close()
            self._controller = None

    def methods(self):
        return self.board, self.acknowledge, self.confirm, self.search, self.undo, self.correct, self.timing

    def _run(self, action, *args):
        try:
            if self._controller is None:
                raise InvalidRequest('Open a draft first.')
            return {'ok': True, 'value': action(self._controller, *args)}
        except (RejectedDisplay, RejectedPick) as error:
            messages = {
                'stale': 'The board changed. Check the pick and confirm again.',
                'conflict': 'That confirmation was already used for a different action.',
                'roster_full': 'The on-clock team has no active roster spaces left.',
            }
            return {'ok': False, 'code': str(error), 'message': messages.get(str(error), 'The draft could not apply that action.')}
        except InvalidRequest as error:
            return {'ok': False, 'code': 'invalid', 'message': str(error)}
        except (DataError, OSError, sqlite3.Error):
            return {'ok': False, 'code': 'draft_error', 'message': 'Draft data could not be loaded. Check the workspace and pinned pack.'}

    def timing(self, session_id=None, sample=None):
        return self._run(DraftController.timing, session_id, sample)

    def board(self, session_id=None, filters=None, selected_uid=None, entry=None):
        return self._run(DraftController.board, session_id, filters, selected_uid, entry)

    def acknowledge(self, session_id=None, display_id=None):
        return self._run(DraftController.acknowledge, session_id, display_id)

    def confirm(self, session_id=None, display_id=None, submission_id=None, expected_seq=None, pick=None, team=None, player=None):
        return self._run(DraftController.confirm, session_id, display_id, submission_id, expected_seq, pick, team, player)

    def search(self, session_id=None, display_id=None, query=None, facets=None, target=None):
        return self._run(DraftController.search, session_id, display_id, query, facets, target)

    def undo(self, session_id=None, display_id=None, submission_id=None, expected_seq=None, pick=None, team=None, target=None):
        return self._run(DraftController.undo, session_id, display_id, submission_id, expected_seq, pick, team, target)

    def correct(self, session_id=None, display_id=None, submission_id=None, expected_seq=None, pick=None, team=None, player=None, target=None):
        return self._run(DraftController.correct, session_id, display_id, submission_id, expected_seq, pick, team, player, target)
