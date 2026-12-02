import pytest

from objection.gui.output import OutputLog
from objection.gui.server import create_app
from objection.gui.service import CommandService
from objection.state.connection import state_connection

TOKEN = 'test-token-value'


@pytest.fixture
def client():
    state_connection.agent = None
    log = OutputLog()
    service = CommandService(log)
    app = create_app(service, TOKEN)
    app.config['TESTING'] = True
    return app.test_client()


def auth(token=TOKEN):
    return {'X-Objection-Token': token}


def test_api_rejects_requests_without_the_token(client):
    response = client.get('/api/status')

    assert response.status_code == 403


def test_api_rejects_a_wrong_token(client):
    response = client.get('/api/status', headers=auth('guess'))

    assert response.status_code == 403


def test_api_rejects_posts_without_the_token(client):
    # a cross-site page could try this; it must not be able to run commands
    response = client.post('/api/command', json={'command': '!id'})

    assert response.status_code == 403


def test_status_with_the_token(client):
    response = client.get('/api/status', headers=auth())

    assert response.status_code == 200
    assert response.get_json()['connected'] is False


def test_index_page_is_served_without_the_token(client):
    response = client.get('/')

    assert response.status_code == 200
    assert b'objection' in response.data


def test_empty_command_returns_400(client):
    response = client.post('/api/command', json={'command': ''}, headers=auth())

    assert response.status_code == 400
    assert 'empty' in response.get_json()['error'].lower()


def test_command_is_queued_and_returns_a_job_id(client):
    response = client.post('/api/command', json={'command': 'env'}, headers=auth())

    assert response.status_code == 200
    job_id = response.get_json()['job']
    job = client.get(f'/api/jobs/{job_id}', headers=auth()).get_json()
    assert job['id'] == job_id


def test_unknown_job_returns_404(client):
    response = client.get('/api/jobs/doesnotexist', headers=auth())

    assert response.status_code == 404


def test_help_for_unknown_command_returns_404(client):
    response = client.get('/api/help?command=nope%20nothing', headers=auth())

    assert response.status_code == 404


def test_log_rejects_non_numeric_cursor(client):
    response = client.get('/api/log?since=abc', headers=auth())

    assert response.status_code == 400


def test_connect_without_target_returns_400(client):
    response = client.post('/api/connect', json={'connection': 'usb'}, headers=auth())

    assert response.status_code == 400


def test_command_tree_endpoint(client):
    response = client.get('/api/commands', headers=auth())

    assert response.status_code == 200
    names = [c['name'] for c in response.get_json()['commands']]
    assert 'ios' in names and 'android' in names
