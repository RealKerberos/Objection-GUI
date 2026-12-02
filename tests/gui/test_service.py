import sys
import time

import click
import pytest

from objection.gui.output import OutputLog
from objection.gui.service import CommandService, resolve_command
from objection.state.connection import state_connection


@pytest.fixture
def log():
    return OutputLog()


def route_stdout_to(monkeypatch, log: OutputLog) -> None:
    """
        Points sys.stdout at the log, like the real server does. This must be
        called from the test body: pytest restores its own stdout at the start
        of the call phase, which would undo a change made in a fixture.
    """
    monkeypatch.setattr(sys, 'stdout', log)


@pytest.fixture
def service(log):
    state_connection.agent = None
    svc = CommandService(log)
    yield svc
    state_connection.agent = None


def wait_for_job(service: CommandService, job_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = service.job(job_id)
        if job['status'] in ('done', 'failed'):
            return job
        time.sleep(0.02)
    raise AssertionError(f'job {job_id} did not finish')


def test_command_without_connection_fails_with_a_clear_message(service, log):
    job = wait_for_job(service, service.submit_command('env'))

    assert job['status'] == 'failed'
    assert 'Not connected' in job['error']
    texts = [e['text'] for e in log.since(0)['entries']]
    assert '> env' in texts


def test_help_command_runs_through_the_real_repl_and_reaches_the_log(service, log, monkeypatch):
    route_stdout_to(monkeypatch, log)

    # runs the same method the worker calls, on this thread
    service._run_command('help env')

    texts = [e['text'] for e in log.since(0)['entries']]
    # the help text itself, not just the echoed "> help env" line
    assert 'Examples:' in texts


def test_empty_command_is_rejected_before_queueing(service):
    with pytest.raises(ValueError):
        service.submit_command('   ')


def test_command_tree_exposes_runnable_leaves_with_their_paths(service):
    tree = service.command_tree()

    def find(nodes, path):
        for node in nodes:
            if node['path'] == path:
                return node
            hit = find(node['children'], path)
            if hit:
                return hit
        return None

    leaf = find(tree, 'ios keychain dump')
    assert leaf is not None
    assert leaf['runnable'] is True
    assert leaf['meta']


def test_resolve_command_only_accepts_known_names():
    assert resolve_command(['android', 'root', 'disable']) is not None
    assert resolve_command(['android', 'root', 'nope']) is None
    assert resolve_command([]) is None


def test_help_is_read_for_known_commands(service):
    assert 'keychain' in service.command_help('ios keychain dump').lower()


@pytest.mark.parametrize('path', ['../../objection', '..\\..\\secrets', 'env; rm -rf /', 'not a command'])
def test_help_refuses_anything_outside_the_command_tree(service, path):
    with pytest.raises(LookupError):
        service.command_help(path)


def test_connect_requires_a_target_unless_foremost(service):
    with pytest.raises(ValueError):
        service.parse_connect_params({'connection': 'usb', 'target': ''})

    spec = service.parse_connect_params({'connection': 'usb', 'foremost': True})
    assert spec['foremost'] is True
    assert spec['target'] is None


def test_connect_rejects_bad_port_and_unknown_connection_type(service):
    with pytest.raises(ValueError):
        service.parse_connect_params({'connection': 'network', 'target': 'app', 'port': 'abc'})

    with pytest.raises(ValueError):
        service.parse_connect_params({'connection': 'bluetooth', 'target': 'app'})


def test_failed_attach_does_not_exit_the_gui_process(service, log, monkeypatch):
    route_stdout_to(monkeypatch, log)

    # cli.get_agent() calls exit(1) when the target cannot be reached; the GUI
    # must turn that into a failed job instead of shutting down the server
    import objection.gui.service as service_module

    def failing_get_agent():
        click.secho('Frida server or gadget is not running on the target!', fg='red')
        sys.exit(1)

    monkeypatch.setattr(service_module, 'get_agent', failing_get_agent)

    job = wait_for_job(service, service.submit_connect({'connection': 'usb', 'target': 'com.example'}))

    assert job['status'] == 'failed'
    assert 'Could not attach' in job['error']
    assert state_connection.agent is None
    texts = [e['text'] for e in log.since(0)['entries']]
    assert 'Frida server or gadget is not running on the target!' in texts


def test_frida_timeout_during_attach_is_reported_as_a_failed_job(service, log, monkeypatch):
    # the real error from a timed-out injection is a frida exception, not
    # SystemExit; it must also end up as a failed job, not crash the worker
    import frida
    import objection.gui.service as service_module

    route_stdout_to(monkeypatch, log)

    def timing_out_get_agent():
        raise frida.TimedOutError('unexpectedly timed out while waiting for signal from process with PID 2627')

    monkeypatch.setattr(service_module, 'get_agent', timing_out_get_agent)

    job = wait_for_job(service, service.submit_connect({'connection': 'usb', 'target': 'com.termux'}))

    assert job['status'] == 'failed'
    assert job['error'].startswith('TimedOutError')
    assert state_connection.agent is None
    # the worker must still be alive for the next command
    assert wait_for_job(service, service.submit_command('env'))['status'] == 'failed'


def test_status_reports_disconnected_by_default(service):
    status = service.status()

    assert status['connected'] is False
    assert status['pending_jobs'] == 0
