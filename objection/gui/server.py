import hmac
import secrets
import sys
import threading
import webbrowser
from pathlib import Path

from flask import Flask, Response, jsonify, request

from .output import OutputLog
from .service import CommandService

STATIC_DIR = Path(__file__).resolve().parent / 'static'
TOKEN_HEADER = 'X-Objection-Token'


def _json_body() -> dict:
    body = request.get_json(silent=True)
    if body is None:
        return {}
    if not isinstance(body, dict):
        raise ValueError('Expected a JSON object.')
    return body


def create_app(service: CommandService, token: str) -> Flask:
    """
        Builds the Flask app that serves the GUI page and its JSON API.

        Every /api/ route requires the session token in the X-Objection-Token
        header. The token is printed once when the GUI starts. Without this, any
        web page open in the same browser could call the API on localhost and
        run commands, including `!` shell commands.

        :param service:
        :param token:
        :return:
    """

    app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path='/static')

    @app.before_request
    def require_token():
        if not request.path.startswith('/api/'):
            return None

        supplied = request.headers.get(TOKEN_HEADER, '')
        if not hmac.compare_digest(supplied.encode('utf-8'), token.encode('utf-8')):
            return jsonify(error='Missing or invalid GUI token. Open the URL printed by objection.'), 403

        return None

    @app.errorhandler(ValueError)
    def bad_request(e):
        return jsonify(error=str(e)), 400

    @app.errorhandler(LookupError)
    def not_found(e):
        return jsonify(error=str(e)), 404

    @app.errorhandler(RuntimeError)
    def conflict(e):
        return jsonify(error=str(e)), 409

    @app.get('/')
    def index():
        return app.send_static_file('index.html')

    @app.get('/api/status')
    def status():
        return jsonify(service.status())

    @app.get('/api/devices')
    def devices():
        return jsonify(devices=service.list_devices())

    @app.get('/api/applications')
    def applications():
        port = request.args.get('port')
        apps = service.list_applications(
            connection=request.args.get('connection', 'usb'),
            serial=request.args.get('serial') or None,
            host=request.args.get('host') or None,
            port=int(port) if port else None,
        )
        return jsonify(applications=apps)

    @app.post('/api/connect')
    def connect():
        return jsonify(job=service.submit_connect(_json_body()))

    @app.post('/api/disconnect')
    def disconnect():
        return jsonify(job=service.submit_disconnect())

    @app.post('/api/command')
    def command():
        return jsonify(job=service.submit_command(_json_body().get('command', '')))

    @app.post('/api/evaluate')
    def evaluate():
        return jsonify(job=service.submit_evaluate(_json_body().get('source', '')))

    @app.get('/api/commands')
    def commands():
        return jsonify(commands=service.command_tree())

    @app.get('/api/help')
    def help_text():
        return jsonify(help=service.command_help(request.args.get('command', '')))

    @app.get('/api/screen')
    def screen():
        from ..state.connection import state_connection
        from .screen import capture_screen

        # adb only sees Android devices, so an iOS target fails here with a clear error
        serial = request.args.get('serial') or state_connection.device_id or None
        png = capture_screen(serial)

        response = Response(png, mimetype='image/png')
        response.headers['Cache-Control'] = 'no-store'
        return response

    @app.get('/api/log')
    def log():
        since = int(request.args.get('since', 0))
        return jsonify(service.log.since(since))

    @app.get('/api/jobs/<job_id>')
    def job(job_id):
        found = service.job(job_id)
        if found is None:
            raise LookupError(f'Unknown job: {job_id}')
        return jsonify(found)

    return app


def serve(host: str = '127.0.0.1', port: int = 8899, open_browser: bool = True) -> None:
    """
        Runs the GUI until interrupted.

        While it runs, sys.stdout is replaced with an OutputLog so that
        everything objection prints (including Frida agent messages) also
        appears in the browser. The terminal still receives the same output.

        :param host:
        :param port:
        :param open_browser:
        :return:
    """

    original_stdout = sys.stdout
    log = OutputLog(passthrough=original_stdout)
    sys.stdout = log

    service = CommandService(log)
    token = secrets.token_urlsafe(24)
    app = create_app(service, token)
    url = f'http://{host}:{port}/?token={token}'

    # start-up messages go to the terminal only, not into the web console
    print(f'objection GUI running at {url}', file=original_stdout, flush=True)
    print('Keep this terminal open. Press Ctrl+C to stop.', file=original_stdout, flush=True)
    if host not in ('127.0.0.1', 'localhost', '::1'):
        print('Warning: the GUI is reachable from other machines on the network. It can run commands on '
              'your device, so only do this on a trusted network.', file=original_stdout, flush=True)

    # Flask prints its own server banner from inside app.run(); silence it for the same reason
    import flask.cli as flask_cli
    original_banner = flask_cli.show_server_banner
    flask_cli.show_server_banner = lambda *args, **kwargs: None

    try:
        if open_browser:
            threading.Timer(1.0, webbrowser.open, args=(url,)).start()

        app.run(host=host, port=port, debug=False, use_reloader=False, threaded=True)
    finally:
        flask_cli.show_server_banner = original_banner
        service.shutdown()
        sys.stdout = original_stdout
