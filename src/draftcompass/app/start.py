"""Choose local draft inputs without exposing filesystem paths to the board."""

from contextlib import ExitStack, closing
from pathlib import Path
import sqlite3
from uuid import uuid4

from draftcompass.app.backup import MANIFEST, PACK_FILE, WORKSPACE, back_up, check_location, restore
from draftcompass.app.caller import create_page
from draftcompass.app.mock_check import check_log
from draftcompass.app.controller import DraftBridge, DraftController, InvalidRequest, string_argument
from draftcompass.app.instance import workspace_instance
from draftcompass.data.inputs import DataError, data_directory
from draftcompass.data.pack import PackSnapshot, open_pack
from draftcompass.draft.replay import new_draft
from draftcompass.league.workspace import default_workspace, workspace

FILTERS = {'team': None, 'position': None}


def workspace_choices(path):
    with workspace(path) as conn:
        leagues = [dict(row) for row in conn.execute(
            'SELECT version_id, league_name, season FROM league_config_version '
            'ORDER BY season DESC, league_name, version_id'
        )]
        drafts = [dict(row) for row in conn.execute(
            'SELECT draft_id, league_name, season, kind, started_at, pack_id '
            'FROM draft JOIN league_config_version USING (version_id) '
            'ORDER BY started_at DESC, draft_id'
        )]
    return leagues, drafts


class StartBridge(DraftBridge):
    def __init__(self, workspace_path=None, packs_directory=None, *, sample=None, caller_template=None):
        self._caller_template = caller_template
        super().__init__(None)
        self.startup_id = uuid4().hex
        self._path = Path(workspace_path or default_workspace()).resolve()
        self._packs_dir = Path(packs_directory or data_directory() / 'packs').resolve()
        self._sample = sample
        self._sample_started = False
        self._selected_packs = {}
        self._packs = {}
        self._leagues = set()
        self._drafts = {}
        self._catalog_id = None
        self._opened = None
        self._lock = ExitStack()
        self._pick_file = None
        self._pick_folder = None

    def bind_picker(self, pick_file, pick_folder=None):
        self._pick_folder = pick_folder
        self._pick_file = pick_file

    def close(self):
        self._controller = None  # The session ExitStack owns both the controller and the lock.
        self._opened = None
        self._lock.close()

    def methods(self):
        return (*super().methods(), self.drafts, self.choose_workspace, self.choose_pack, self.start, self.start_sample,
                self.home, self.backup, self.restore, self.caller, self.check_mock)

    def _start_action(self, action, *args):
        try:
            return {'ok': True, 'value': action(*args)}
        except (DataError, OSError, sqlite3.Error) as error:
            if isinstance(error, InvalidRequest):
                message = str(error)
            else:
                message = 'Draft setup could not use the selected workspace or pack. Check the file and try again.'
            return {'ok': False, 'code': 'start_error', 'message': message}

    def _require_start(self, startup_id):
        if startup_id != self.startup_id or self._controller is not None:
            raise InvalidRequest('Open the start page again.')

    def _list(self, startup_id):
        self._require_start(startup_id)
        packs = {}
        for directory in (self._packs_dir, self._path.parent / "packs"):
            if not directory.is_dir():
                continue
            for path in sorted(directory.iterdir()):
                match = PACK_FILE.fullmatch(path.name)
                if match and path.is_file():
                    packs[match[1]] = path
        packs.update(self._selected_packs)
        leagues, drafts = workspace_choices(self._path) if self._path.exists() else ([], [])
        self._packs = packs
        self._leagues = {league['version_id'] for league in leagues}
        self._drafts = {draft['draft_id']: draft['pack_id'] for draft in drafts}
        self._catalog_id = uuid4().hex
        self._sample_started = bool(self._sample and self._sample.present)
        return {'catalog_id': self._catalog_id, 'workspace_ready': self._path.is_file(), 'leagues': leagues,
                'drafts': drafts, 'packs': sorted(packs), 'sample_available': self._sample is not None,
                'sample_started': self._sample_started}

    def drafts(self, startup_id=None):
        return self._start_action(self._list, startup_id)

    def _choose(self, startup_id, kind):
        self._require_start(startup_id)
        if self._pick_file is None:
            raise InvalidRequest('The native file picker is unavailable.')
        choice = self._pick_file()
        if choice is None:
            return None
        path = Path(choice).resolve()
        check_location(path)
        if any((parent / MANIFEST).exists() for parent in path.parents):
            raise InvalidRequest('Use Restore to open a backup in a new folder.')
        if self._sample and path.is_relative_to(self._sample.folder):
            raise InvalidRequest('Open the fictional files through Sample practice.')
        if kind == 'workspace':
            workspace_choices(path)
            self._path = path
        else:
            try:
                with closing(open_pack(path)) as pack:
                    pack_id = pack.execute('SELECT pack_id FROM data_pack').fetchone()[0]
            except (DataError, OSError, sqlite3.Error) as error:
                raise InvalidRequest('The selected file is not a valid DraftCompass data pack.') from error
            self._selected_packs[pack_id] = path
        return self._list(startup_id)

    def choose_workspace(self, startup_id=None):
        return self._start_action(self._choose, startup_id, 'workspace')

    def choose_pack(self, startup_id=None):
        return self._start_action(self._choose, startup_id, 'pack')

    def _require_catalog(self, startup_id, catalog_id):
        self._require_start(startup_id)
        if catalog_id != self._catalog_id or not catalog_id:
            raise InvalidRequest('Refresh the draft list before continuing.')

    def _folder(self):
        if not self._pick_folder:
            raise InvalidRequest('The native folder picker is unavailable.')
        choice = self._pick_folder()
        if choice is None:
            return None
        path = Path(choice).resolve()
        check_location(path)
        if self._sample and path.is_relative_to(self._sample.folder):
            raise InvalidRequest('Choose a folder outside Sample practice.')
        return path

    def _transfer(self, startup, catalog, restoring):
        self._require_catalog(startup, catalog)
        source = self._folder() if restoring else None
        if restoring and source is None:
            return None
        parent = self._folder()
        if parent is None:
            return None
        if any((p / MANIFEST).exists() for p in (parent, *parent.parents)):
            raise InvalidRequest('Choose a destination outside the backup.')
        notices = []
        if restoring:
            try:
                folder = restore(source, parent, notices=notices)
            except (ValueError, OSError, sqlite3.Error, RecursionError) as error:
                raise InvalidRequest('Backup damaged or incomplete, or destination unavailable. '
                                     'Nothing was replaced. Check the folder and try again.') from error
            self._path = folder / WORKSPACE
            self._selected_packs.clear()
        else:
            folder = back_up(self._path, self._packs, parent)
        return {'folder': folder.name, 'notice': ' '.join(notices), 'catalog': self._list(startup) if restoring else None}

    def backup(self, startup=None, catalog=None):
        return self._start_action(self._transfer, startup, catalog, False)

    def restore(self, startup=None, catalog=None):
        return self._start_action(self._transfer, startup, catalog, True)

    def _practice(self, startup, catalog, draft, checking, mock=None, seed=None):
        self._require_catalog(startup, catalog)
        pin = self._drafts.get(string_argument(draft, 'practice draft'))
        if pin not in self._packs:
            raise InvalidRequest('Choose the pack pinned to the practice draft.')
        if checking:
            choice = self._pick_file(log=True) if self._pick_file else None
        else:
            if not self._caller_template:
                raise InvalidRequest('Reinstall the app to create a practice caller.')
            choice = self._folder()
        if not choice:
            return 'Canceled.'
        with closing(PackSnapshot(self._packs[pin])) as pack:
            if checking:
                return check_log(self._path, draft, pack, Path(choice))
            if any((p / MANIFEST).exists() for p in (choice, *choice.parents)):
                raise InvalidRequest('Keep the caller outside backup folders.')
            name = create_page(self._caller_template, self._path, draft, pack, choice, mock, seed)
            return f'Open {name} in your browser, then resume the practice draft here.'

    def caller(self, startup=None, catalog=None, draft=None, mock=None, seed=None):
        return self._start_action(self._practice, startup, catalog, draft, False, mock, seed)

    def check_mock(self, startup=None, catalog=None, draft=None):
        return self._start_action(self._practice, startup, catalog, draft, True)

    def _activate(self, hold, path, draft_id, pack, request):
        controller = DraftController(path, draft_id, pack)
        hold.callback(controller.close)
        result = {'session': controller.session_id, 'view': controller.board(controller.session_id, FILTERS)}
        self._lock = hold.pop_all()
        self._controller = controller
        self._opened = (request, result)
        return result

    def _open(self, startup_id, catalog_id, mode, identifier, pack_id, kind):
        request = (startup_id, catalog_id, mode, identifier, pack_id, kind)
        if self._opened and self._opened[0] == request:
            return self._opened[1]
        self._require_catalog(startup_id, catalog_id)
        identifier = string_argument(identifier, 'draft or league ID')
        pack_id = string_argument(pack_id, 'pack ID')
        pack = self._packs.get(pack_id)
        if pack is None:
            raise InvalidRequest('Choose an installed data pack. For an existing draft, restore its pinned pack.')
        if mode == 'resume' and kind is None:
            if self._drafts.get(identifier) != pack_id:
                raise InvalidRequest('Resume requires the exact data pack pinned to this draft.')
        elif mode == 'new' and kind in ('live', 'practice'):
            if identifier not in self._leagues:
                raise InvalidRequest('Choose an imported league configuration.')
        else:
            raise InvalidRequest('Choose whether to resume or start a draft.')
        with ExitStack() as hold:
            path = hold.enter_context(workspace_instance(self._path))
            pack = hold.enter_context(closing(PackSnapshot(pack)))
            if pack.pack_id != pack_id:
                raise InvalidRequest('The selected pack changed. Refresh the draft list.')
            draft_id = identifier
            if mode == 'new':
                draft_id = f'draft-{catalog_id}'
                with workspace(path) as conn:
                    existing = conn.execute(
                        'SELECT version_id, pack_id, kind FROM draft WHERE draft_id = ?', (draft_id,)
                    ).fetchone()
                if existing is None:
                    new_draft(path, identifier, pack, kind=kind, draft_id=draft_id)
                elif tuple(existing) != (identifier, pack_id, kind):
                    raise InvalidRequest('Refresh the list before starting a different draft.')
            return self._activate(hold, path, draft_id, pack, request)

    def start(self, startup_id=None, catalog_id=None, mode=None, identifier=None, pack_id=None, kind=None):
        return self._start_action(self._open, startup_id, catalog_id, mode, identifier, pack_id, kind)

    def _open_sample(self, startup_id, catalog_id, mode):
        request = (startup_id, catalog_id, 'sample', mode)
        if self._opened and self._opened[0] == request:
            return self._opened[1]
        self._require_catalog(startup_id, catalog_id)
        if self._sample is None or mode not in ('resume', 'new') or (mode == 'new' and not self._sample_started):
            raise InvalidRequest('Open Sample practice from the Drafts page.')
        sample_id = f'sample-{catalog_id}'
        try:
            self._sample.prepare(sample_id)
            metadata = self._sample.owned_metadata()
            with ExitStack() as hold:
                path = hold.enter_context(workspace_instance(self._sample.workspace_path))
                pack = hold.enter_context(closing(PackSnapshot(self._sample.pack_path, metadata['pack_digest'])))
                draft_id = self._sample.draft(metadata, pack, sample_id if mode == 'new' else None)
                return self._activate(hold, path, draft_id, pack, request)
        except (DataError, OSError, sqlite3.Error) as error:
            raise InvalidRequest('Sample practice could not be opened. Close any other sample window and check the sample files.') from error

    def start_sample(self, startup_id=None, catalog_id=None, mode=None):
        return self._start_action(self._open_sample, startup_id, catalog_id, mode)

    def _home(self, session):
        if self._controller is None or session != self._controller.session_id:
            raise InvalidRequest('This draft session is no longer active.')
        self.close()
        return self._list(self.startup_id)

    def home(self, session=None):
        return self._start_action(self._home, session)
