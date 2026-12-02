import os
import shutil
from pathlib import Path
from typing import Optional


class AdbState(object):
    """ The adb binary chosen with --adb-path. None means "find adb on PATH". """

    def __init__(self) -> None:
        self.path: Optional[str] = None


adb_state = AdbState()


def resolve_adb(path: Optional[str] = None) -> str:
    """
        Returns the adb executable to use. ``path`` may be the platform-tools
        folder or the adb executable itself. Without a path, adb is looked up
        on PATH.

        :param path:
        :return:
    """

    if path:
        candidate = Path(os.path.expanduser(path.strip().strip('"')))
        if candidate.is_dir():
            candidate = candidate / ('adb.exe' if os.name == 'nt' else 'adb')
        if not candidate.is_file():
            raise ValueError(f'adb not found at {candidate}')
        return str(candidate)

    found = shutil.which('adb')
    if found is None:
        raise RuntimeError('adb was not found on PATH. Pass --adb-path with the platform-tools folder.')
    return found
