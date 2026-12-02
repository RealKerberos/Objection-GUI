import subprocess

import pytest

import objection.gui.adb as adb_module
import objection.gui.screen as screen
from objection.gui.output import OutputLog
from objection.gui.server import create_app
from objection.gui.service import CommandService

TOKEN = 'screen-test-token'
PNG = b'\x89PNG\r\n\x1a\n' + b'fake-image-data'


class FakeProc:
    def __init__(self, stdout=b'', stderr=b'', returncode=0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


@pytest.fixture
def adb_present(monkeypatch):
    monkeypatch.setattr(adb_module.shutil, 'which', lambda name: '/usr/bin/adb')


def test_serial_with_shell_or_option_characters_is_rejected():
    for bad in ['-x', 'a;rm -rf /', 'a b', '', 'x' * 200]:
        with pytest.raises(ValueError):
            screen.capture_screen(bad)


def test_missing_adb_gives_a_clear_error(monkeypatch):
    monkeypatch.setattr(adb_module.shutil, 'which', lambda name: None)

    with pytest.raises(RuntimeError, match='adb was not found'):
        screen.capture_screen('R38F10ELLLJ')


def test_capture_runs_adb_for_the_given_serial_and_returns_png(adb_present, monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return FakeProc(stdout=PNG)

    monkeypatch.setattr(screen.subprocess, 'run', fake_run)

    assert screen.capture_screen('R38F10ELLLJ') == PNG
    assert calls[0] == ['/usr/bin/adb', '-s', 'R38F10ELLLJ', 'exec-out', 'screencap', '-p']


def test_capture_without_serial_uses_default_device(adb_present, monkeypatch):
    calls = []
    monkeypatch.setattr(screen.subprocess, 'run', lambda command, **kw: calls.append(command) or FakeProc(stdout=PNG))

    screen.capture_screen(None)

    assert calls[0] == ['/usr/bin/adb', 'exec-out', 'screencap', '-p']


def test_adb_error_message_is_passed_on(adb_present, monkeypatch):
    monkeypatch.setattr(screen.subprocess, 'run',
                        lambda command, **kw: FakeProc(stderr=b'error: more than one device', returncode=1))

    with pytest.raises(RuntimeError, match='more than one device'):
        screen.capture_screen(None)


def test_non_png_output_is_not_returned_as_an_image(adb_present, monkeypatch):
    monkeypatch.setattr(screen.subprocess, 'run', lambda command, **kw: FakeProc(stdout=b'<html>oops'))

    with pytest.raises(RuntimeError):
        screen.capture_screen(None)


def test_timeout_is_reported(adb_present, monkeypatch):
    def hang(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs.get('timeout'))

    monkeypatch.setattr(screen.subprocess, 'run', hang)

    with pytest.raises(RuntimeError, match='Timed out'):
        screen.capture_screen(None)


@pytest.fixture
def client():
    app = create_app(CommandService(OutputLog()), TOKEN)
    app.config['TESTING'] = True
    return app.test_client()


def test_screen_endpoint_returns_png_with_token(client, monkeypatch):
    seen = {}

    def fake_capture(serial=None, timeout=10.0):
        seen['serial'] = serial
        return PNG

    monkeypatch.setattr(screen, 'capture_screen', fake_capture)

    response = client.get('/api/screen?serial=R38F10ELLLJ', headers={'X-Objection-Token': TOKEN})

    assert response.status_code == 200
    assert response.mimetype == 'image/png'
    assert response.data == PNG
    assert seen['serial'] == 'R38F10ELLLJ'


def test_screen_endpoint_requires_token(client):
    response = client.get('/api/screen')

    assert response.status_code == 403


def test_screen_endpoint_reports_capture_failure_as_json(client, monkeypatch):
    def failing(serial=None, timeout=10.0):
        raise RuntimeError('Could not capture the device screen: device offline')

    monkeypatch.setattr(screen, 'capture_screen', failing)

    response = client.get('/api/screen', headers={'X-Objection-Token': TOKEN})

    assert response.status_code == 409
    assert 'device offline' in response.get_json()['error']
