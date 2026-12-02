import queue
import threading
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Callable, Optional

import frida

from .output import OutputLog
from ..console.cli import get_agent
from ..console.commands import COMMANDS
from ..console.repl import Repl
from ..state.connection import state_connection
from ..state.device import device_state
from ..utils.helpers import warn_about_older_operating_systems

HELPFILES_DIR = Path(__file__).resolve().parent.parent / 'console' / 'helpfiles'

CONNECTION_TYPES = ('usb', 'network', 'local')


class HeadlessRepl(Repl):
    """
        The REPL's command dispatch, without the prompt_toolkit session.

        Repl.run_command only needs the command tree, so this lets the GUI
        reuse exactly the same command implementations as the terminal REPL
        without requiring a terminal.
    """

    def __init__(self) -> None:
        self.cli = None
        self.completer = None
        self.commands_repository = COMMANDS
        self.session = None


class CommandService(object):
    """
        Owns the objection state for the GUI.

        Objection's state (state_connection, the Frida agent, the file
        manager's working directory...) is global and not thread-safe, so all
        state-changing work (connect, disconnect, commands) is queued and run
        one at a time on a single worker thread. Read-only queries (status,
        device lists, command tree) run directly.

        Everything the commands print lands in ``log``, which the UI polls.
    """

    def __init__(self, log: OutputLog, max_jobs: int = 200) -> None:
        self.log = log
        self.repl = HeadlessRepl()

        self._max_jobs = max_jobs
        self._jobs: OrderedDict = OrderedDict()
        self._jobs_lock = threading.Lock()
        self._queue: queue.Queue = queue.Queue()

        self._worker = threading.Thread(target=self._work, name='objection-gui-worker', daemon=True)
        self._worker.start()

    # ------------------------------------------------------------------
    # job queue
    # ------------------------------------------------------------------

    def _enqueue(self, label: str, fn: Callable[[], None]) -> str:
        job_id = uuid.uuid4().hex[:12]
        job = {'id': job_id, 'label': label, 'status': 'queued', 'error': None}

        with self._jobs_lock:
            self._jobs[job_id] = job
            while len(self._jobs) > self._max_jobs:
                self._jobs.popitem(last=False)

        self._queue.put((job_id, fn))
        return job_id

    def _set_job(self, job_id: str, **changes) -> None:
        with self._jobs_lock:
            if job_id in self._jobs:
                self._jobs[job_id].update(changes)

    def _work(self) -> None:
        while True:
            job_id, fn = self._queue.get()
            self._set_job(job_id, status='running')
            try:
                fn()
                self._set_job(job_id, status='done')
            except (Exception, SystemExit) as e:
                message = f'{type(e).__name__}: {e}' if str(e) else type(e).__name__
                self.log.add_line(f'Error: {message}', 'error')
                self._set_job(job_id, status='failed', error=message)
            finally:
                self._queue.task_done()

    def job(self, job_id: str) -> Optional[dict]:
        with self._jobs_lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None

    def _pending_count(self) -> int:
        with self._jobs_lock:
            return sum(1 for j in self._jobs.values() if j['status'] in ('queued', 'running'))

    # ------------------------------------------------------------------
    # commands
    # ------------------------------------------------------------------

    def submit_command(self, text: str) -> str:
        text = (text or '').strip()
        if not text:
            raise ValueError('Command is empty.')

        return self._enqueue(text, lambda: self._run_command(text))

    def _run_command(self, text: str) -> None:
        self.log.add_line(f'> {text}', 'cmd')

        if text in ('exit', 'quit', 'bye'):
            self.log.add_line('Use "Disconnect" in the top bar to detach from the target.')
            return

        if text in ('resume', 'res'):
            self._require_agent().resume()
            self.log.add_line('Resumed attached process.')
            return

        # reconnect / reset / reconnect_spawn are handled by the REPL loop
        # in the terminal; reuse the same handler here
        if Repl.handle_reconnect(text):
            return

        if text == 'evaluate':
            # the terminal opens a multiline editor here, which a GUI cannot
            # provide; the JavaScript panel does the same job
            self.log.add_line('Use the "Evaluate JavaScript" panel, or `evaluate <file>` to run a file.')
            return

        # help and OS commands work without a target; everything else needs one
        needs_agent = not (text.startswith('!') or text.split()[0] == 'help')
        if needs_agent:
            self._require_agent()

        self.repl.run_command(text)

    def submit_evaluate(self, source: str) -> str:
        if not source or not source.strip():
            raise ValueError('JavaScript is empty.')

        return self._enqueue('evaluate', lambda: self._evaluate(source))

    def _evaluate(self, source: str) -> None:
        self._require_agent()
        self.log.add_line('> evaluate (from the JavaScript panel)', 'cmd')
        state_connection.get_api().evaluate(source)
        self.log.add_line('JavaScript evaluated.')

    # ------------------------------------------------------------------
    # connection
    # ------------------------------------------------------------------

    @staticmethod
    def parse_connect_params(params: dict) -> dict:
        """
            Validates the connection form and normalises it.

            :param params:
            :return:
        """

        connection = params.get('connection') or 'usb'
        if connection not in CONNECTION_TYPES:
            raise ValueError(f'Unknown connection type: {connection}')

        target = (params.get('target') or '').strip() or None
        foremost = bool(params.get('foremost'))
        if target is None and not foremost:
            raise ValueError('Enter a target (app name, bundle id, process name or pid), or pick "Foremost app".')

        try:
            port = int(params.get('port') or 27042)
        except (TypeError, ValueError):
            raise ValueError('Port must be a number.')

        uid = params.get('uid')
        try:
            uid = int(uid) if uid not in (None, '') else None
        except (TypeError, ValueError):
            raise ValueError('UID must be a number.')

        return {
            'connection': connection,
            'host': (params.get('host') or '127.0.0.1').strip(),
            'port': port,
            'serial': (params.get('serial') or '').strip() or None,
            'target': target,
            'spawn': bool(params.get('spawn')),
            'no_pause': bool(params.get('no_pause')),
            'foremost': foremost,
            'uid': uid,
        }

    def submit_connect(self, params: dict) -> str:
        spec = self.parse_connect_params(params)
        label = f"connect {spec['target'] or 'foremost app'}"
        return self._enqueue(label, lambda: self._connect(spec))

    def _connect(self, spec: dict) -> None:
        self._teardown_agent()
        self._apply_connection(spec)

        self.log.add_line(f"Attaching to {spec['target'] or 'the foremost app'}...", 'info')

        try:
            agent = get_agent()
        except SystemExit:
            # cli.get_agent and the agent exit the process on failure; the
            # reason has already been printed to the log
            raise RuntimeError('Could not attach to the target (see messages above).')

        state_connection.set_agent(agent)
        warn_about_older_operating_systems()
        self.log.add_line('Connected.')

    def submit_disconnect(self) -> str:
        return self._enqueue('disconnect', self._disconnect)

    def _disconnect(self) -> None:
        if state_connection.agent is None:
            self.log.add_line('Not connected.')
            return

        self._teardown_agent()
        self.log.add_line('Disconnected.')

    @staticmethod
    def _apply_connection(spec: dict) -> None:
        # mirrors what the `objection` CLI group does with its flags
        if spec['connection'] == 'network':
            state_connection.use_network()
            state_connection.host = spec['host']
            state_connection.port = spec['port']
        elif spec['connection'] == 'local':
            state_connection.use_local()
            state_connection.host = None
            state_connection.port = None
        else:
            state_connection.use_usb()
            state_connection.host = None
            state_connection.port = None

        state_connection.device_id = spec['serial']
        state_connection.name = spec['target']
        state_connection.spawn = spec['spawn']
        state_connection.no_pause = spec['no_pause']
        state_connection.foremost = spec['foremost']
        state_connection.debugger = False
        state_connection.uid = spec['uid']

    @staticmethod
    def _teardown_agent() -> None:
        agent = state_connection.agent
        if agent is None:
            return

        try:
            agent.teardown()
        except Exception:
            pass

        try:
            if agent.session is not None:
                agent.session.detach()
        except Exception:
            pass

        # Agent registers its teardown with atexit. Clearing the script stops
        # that second teardown from unloading an already destroyed script.
        agent.script = None
        state_connection.agent = None

    @staticmethod
    def _require_agent():
        agent = state_connection.agent
        if agent is None:
            raise RuntimeError('Not connected. Connect to a target first.')
        return agent

    # ------------------------------------------------------------------
    # queries (run directly, not queued)
    # ------------------------------------------------------------------

    def status(self) -> dict:
        result = {'connected': False, 'pending_jobs': self._pending_count()}

        agent = state_connection.agent
        if agent is None:
            return result

        platform = getattr(device_state, 'platform', None)
        result.update({
            'connected': True,
            'target': state_connection.name,
            'pid': agent.pid,
            'resumed': agent.resumed,
            'connection': state_connection.device_type,
            'device_id': state_connection.device_id,
            'device_name': getattr(agent.device, 'name', None),
            'platform': platform.name if platform is not None else None,
            'os_version': getattr(device_state, 'version', None),
        })
        return result

    @staticmethod
    def list_devices() -> list:
        return [{'id': d.id, 'name': d.name, 'type': d.type} for d in frida.enumerate_devices()]

    @staticmethod
    def list_applications(connection: str, serial: Optional[str] = None,
                          host: Optional[str] = None, port: Optional[int] = None) -> list:
        device = _resolve_device(connection, serial, host, port)
        apps = device.enumerate_applications()
        listed = [{'identifier': a.identifier, 'name': a.name, 'pid': a.pid} for a in apps]
        return sorted(listed, key=lambda a: a['name'].lower())

    def command_tree(self) -> list:
        return _walk_commands(COMMANDS, [])

    def command_help(self, path: str) -> str:
        node = resolve_command(path.split())
        if node is None:
            raise LookupError(f'Unknown command: {path}')

        helpfile = HELPFILES_DIR / ('.'.join(path.split()) + '.txt')
        if not helpfile.exists():
            return 'No help is available for this command.'

        return helpfile.read_text(encoding='utf-8')

    def shutdown(self) -> None:
        """ Detaches from the target. Called when the GUI server stops. """
        self._teardown_agent()


def resolve_command(tokens: list) -> Optional[dict]:
    """
        Finds the command node for a list of command words, e.g.
        ['ios', 'keychain', 'dump']. Only names that exist in the command
        tree are accepted, so user input never reaches the filesystem.

        :param tokens:
        :return:
    """

    if not tokens:
        return None

    node_dict = COMMANDS
    node = None
    for token in tokens:
        if token not in node_dict:
            return None
        node = node_dict[token]
        node_dict = node.get('commands', {})

    return node


def _walk_commands(tree: dict, prefix: list) -> list:
    items = []
    for name, spec in tree.items():
        path = prefix + [name]
        items.append({
            'name': name,
            'path': ' '.join(path),
            'meta': spec.get('meta', ''),
            'runnable': 'exec' in spec,
            'children': _walk_commands(spec['commands'], path) if 'commands' in spec else [],
        })
    return items


def _resolve_device(connection: str, serial: Optional[str], host: Optional[str], port: Optional[int]):
    if serial:
        return frida.get_device(serial)

    if connection == 'network':
        return frida.get_device_manager().add_remote_device(f"{host or '127.0.0.1'}:{port or 27042}")

    wanted = 'local' if connection == 'local' else 'usb'
    for device in frida.enumerate_devices():
        if device.type == wanted:
            return device

    raise LookupError(f'No {wanted} device found.')
