"""Hold one operating-system lock for each local Windows draft workspace."""

from contextlib import contextmanager
from pathlib import Path
import sys

from draftcompass.data.inputs import DataError, MissingInput


@contextmanager
def workspace_instance(workspace):
    path = Path(workspace).resolve()
    if not path.is_file():
        raise MissingInput(f'Missing DraftCompass workspace: {path}')
    lock_path = path.with_name(path.name + '.draftcompass.lock')
    with lock_path.open('a+b') as handle:
        try:
            if sys.platform == 'win32':
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise DataError('This workspace is already open in DraftCompass or its instance lock is unavailable.') from error
        # The operating system releases the lock when the handle closes or the process exits.
        yield path
