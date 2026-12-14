"""Own one desktop draft session and validate the board-to-write boundary."""

from collections import OrderedDict
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3
from threading import RLock
from uuid import uuid4

from draftcompass.advise import advise, canonical_json, record_display
from draftcompass.advise.board import RANKED_LIMIT
from draftcompass.advise.record import RejectedDisplay
from draftcompass.data.inputs import DataError
from draftcompass.data.registry import POSITIONS, TEAMS
from draftcompass.draft.replay import RejectedPick, submit


class InvalidRequest(DataError):
    """An invalid request from the local desktop page."""


@dataclass
class Display:
    token: str
    payload: str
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


class DraftController:
    def __init__(self, workspace, draft_id, pack):
        self._workspace = Path(workspace).resolve()
        self._draft_id = string_argument(draft_id, 'draft ID')
        self._pack = Path(pack).resolve()
        self.session_id = uuid4().hex
        self._gate = RLock()
        self._display = None
        self._submissions = OrderedDict()

    def _require_session(self, session_id):
        if session_id != self.session_id:
            raise InvalidRequest('This draft session is no longer active.')

    def board(self, session_id, filters, selected_uid=None):
        self._require_session(session_id)
        filters = checked_filters(filters)
        selected_uid = string_argument(selected_uid, 'player ID', optional=True)
        with self._gate:
            result = advise(self._workspace, self._draft_id, self._pack, **filters, selected=selected_uid, desktop=True)
            rows = result.pop('ranked_all')
            filtered = any(filters.values())
            visible_rows = rows[:RANKED_LIMIT] if filtered else rows
            visible_uids = {player['player_uid'] for player in visible_rows}
            if selected_uid is not None and selected_uid not in visible_uids:
                result['selection'] = None
                result['selected_stats'] = None
            slots = [*visible_rows]
            if filtered:
                slots.extend([None] * (RANKED_LIMIT - len(slots)))
            owner = result['owner_roster']
            upcoming = result['next_owned_pick']
            on_clock = result['on_clock']
            result.update(display_slots=slots, player_matches=len(rows),
                          picks_before_turn=upcoming - on_clock['overall_pick'] - 1 if upcoming is not None else None)
            # Only the rendered candidate subset belongs in this audit. Phase D's
            # unranked pool is used by Other independently of the displayed list.
            result.pop('unranked')
            result.pop('unranked_count')
            result['owner_is_on_clock'] = bool(on_clock and on_clock['team_id'] == owner['team_id'])
            payload = canonical_json(result)
            if self._display is None or self._display.payload != payload:
                self._display = Display(uuid4().hex, payload)
            return {'display_id': self._display.token, 'board': result}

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

    def confirm(self, session_id, display_id, submission_id, expected_seq, pick, team, player):
        self._require_session(session_id)
        request = (
            string_argument(display_id, 'display ID'), number_argument(expected_seq, 'event sequence', 0),
            number_argument(pick, 'overall pick', 1), string_argument(team, 'team ID'),
            string_argument(player, 'player ID'),
        )
        submission_id = string_argument(submission_id, 'submission ID')
        with self._gate:
            prior = self._submissions.get(submission_id)
            if prior:
                previous_request, result = prior
                if request != previous_request:
                    raise RejectedPick('conflict')
                return {**result, 'retried': True}
            display = self._current_display(display_id)
            data = json.loads(display.payload)
            current, picked = data['on_clock'], data['selection']
            if current is None or data['after_seq'] != expected_seq or (current['overall_pick'], current['team_id']) != (pick, team):
                raise RejectedPick('stale')
            if picked is None or picked['status'] != 'selected' or picked['player']['player_uid'] != player:
                raise InvalidRequest('Choose a player on the current board first.')
            if not display.acknowledged:
                raise InvalidRequest('Wait for the selected board to appear before confirming.')
            result = submit(self._workspace, self._draft_id, self._pack, 'pick_confirmed', submission_id,
                            expected_seq, pick, team, player)
            self._submissions[submission_id] = (request, result)
            if len(self._submissions) > 32:
                self._submissions.popitem(last=False)
            return result


class DraftBridge:
    """Explicit callables for the pinned local webview and the browser test adapter."""

    def __init__(self, controller):
        self._controller = controller

    def methods(self):
        return self.board, self.acknowledge, self.confirm

    def _run(self, action, *args):
        try:
            return {'ok': True, 'value': action(*args)}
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

    def board(self, session_id=None, filters=None, selected_uid=None):
        return self._run(self._controller.board, session_id, filters, selected_uid)

    def acknowledge(self, session_id=None, display_id=None):
        return self._run(self._controller.acknowledge, session_id, display_id)

    def confirm(self, session_id=None, display_id=None, submission_id=None, expected_seq=None, pick=None, team=None, player=None):
        return self._run(self._controller.confirm, session_id, display_id, submission_id, expected_seq, pick, team, player)
