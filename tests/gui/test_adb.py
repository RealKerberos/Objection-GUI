import os

import pytest

import objection.gui.adb as adb


@pytest.fixture(autouse=True)
def reset_adb_state():
    adb.adb_state.path = None
    yield
    adb.adb_state.path = None


def fake_adb_folder(tmp_path):
    """ A platform-tools folder with an adb executable in it (contents do not matter here). """
    name = 'adb.exe' if os.name == 'nt' else 'adb'
    (tmp_path / name).write_bytes(b'')
    return tmp_path


def test_folder_path_resolves_to_adb_inside_it(tmp_path):
    folder = fake_adb_folder(tmp_path)

    resolved = adb.resolve_adb(str(folder))

    assert os.path.basename(resolved).startswith('adb')
    assert os.path.dirname(resolved) == str(folder)


def test_adb_executable_path_is_accepted_directly(tmp_path):
    folder = fake_adb_folder(tmp_path)
    exe = folder / ('adb.exe' if os.name == 'nt' else 'adb')

    assert adb.resolve_adb(str(exe)) == str(exe)


def test_missing_path_is_an_error(tmp_path):
    with pytest.raises(ValueError, match='not found'):
        adb.resolve_adb(str(tmp_path / 'nope'))


def test_no_path_falls_back_to_path_lookup(monkeypatch):
    monkeypatch.setattr(adb.shutil, 'which', lambda name: '/usr/bin/adb')

    assert adb.resolve_adb(None) == '/usr/bin/adb'


def test_no_path_and_no_adb_on_path_is_a_clear_error(monkeypatch):
    monkeypatch.setattr(adb.shutil, 'which', lambda name: None)

    with pytest.raises(RuntimeError, match='--adb-path'):
        adb.resolve_adb(None)
