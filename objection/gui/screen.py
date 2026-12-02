import re
import subprocess
from typing import Optional

from .adb import adb_state, resolve_adb

PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'

# adb serials are things like "R38F10ELLLJ" or "192.168.1.5:5555". Anything
# else is rejected, so a value from the browser can never become an option.
SERIAL_PATTERN = re.compile(r'^[A-Za-z0-9._:\-]{1,128}$')


def capture_screen(serial: Optional[str] = None, timeout: float = 10.0, adb_path: Optional[str] = None) -> bytes:
    """
        Takes one screenshot of an Android device with `adb exec-out screencap`.

        :param serial: the adb serial of the device, or None when only one device is attached
        :param timeout: seconds to wait before giving up
        :param adb_path: the adb executable or platform-tools folder; defaults to the ADB panel's choice
        :return: the screenshot as PNG bytes
    """

    if serial is not None and not SERIAL_PATTERN.match(serial):
        raise ValueError('Invalid device serial.')

    adb = resolve_adb(adb_path or adb_state.path)

    command = [adb]
    if serial:
        command += ['-s', serial]
    command += ['exec-out', 'screencap', '-p']

    try:
        proc = subprocess.run(command, capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        raise RuntimeError('Timed out while capturing the device screen.')

    if proc.returncode != 0 or not proc.stdout.startswith(PNG_SIGNATURE):
        reason = proc.stderr.decode('utf-8', 'replace').strip() or 'screencap returned no image'
        raise RuntimeError(f'Could not capture the device screen: {reason}')

    return proc.stdout
