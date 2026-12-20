from fastapi.testclient import TestClient

from apps.api.app.database import DatabaseStatus
from apps.api.app.main import create_app
from apps.api.app.settings import Settings


class ProbeDatabase:
    def __init__(self, status='ok'):
        self.status = status
        self.closed = False

    async def health(self):
        return DatabaseStatus(status=self.status, server_version='test-only' if self.status == 'ok' else None)

    async def close(self):
        self.closed = True


def test_liveness_and_readiness_are_distinct_and_connection_is_closed():
    db = ProbeDatabase('unavailable')
    settings = Settings(_env_file=None, app_environment='test')
    with TestClient(create_app(settings, db)) as client:
        assert client.get('/api/v1/health/live').status_code == 200
        response = client.get('/api/v1/health/ready')
        assert response.status_code == 503
        assert response.json()['status'] == 'unavailable'
        assert 'X-Request-ID' in response.headers
    assert db.closed


def test_public_metadata_has_real_connection_state_without_credentials_or_private_materials():
    settings = Settings(_env_file=None, app_environment='test', database_url='postgresql+psycopg://demo:NEVER_RETURN_THIS@localhost/db')
    with TestClient(create_app(settings, ProbeDatabase())) as client:
        response = client.get('/api/v1/system')
        assert response.status_code == 200
        body = response.json()
        assert body['database']['status'] == 'ok'
        assert len(body['modules']) == 4
        assert {item['id'] for item in body['modules'] if item['state'] == 'available'} == {'sources','learn','analysis','courtroom'}
        assert 'NEVER_RETURN_THIS' not in response.text
        assert 'teacher_private' not in response.text


def test_unimplemented_routes_are_not_misrepresented_as_running_business_endpoints():
    with TestClient(create_app(Settings(_env_file=None), ProbeDatabase())) as client:
        response = client.post('/api/v1/nonexistent', json={'teacher': True})
        assert response.status_code == 404
        assert response.json()['code'] == 'NOT_FOUND'
        assert response.json()['request_id']
        actual_schema = client.get('/openapi.json').json()
        assert '/api/v1/nonexistent' not in actual_schema['paths']


def test_cors_allows_only_local_frontend_origins():
    with TestClient(create_app(Settings(_env_file=None), ProbeDatabase())) as client:
        good = client.get('/api/v1/system', headers={'Origin': 'http://127.0.0.1:5173'})
        bad = client.get('/api/v1/system', headers={'Origin': 'https://unrelated.invalid'})
        assert good.headers['access-control-allow-origin'] == 'http://127.0.0.1:5173'
        assert 'access-control-allow-origin' not in bad.headers


def test_model_runtime_is_wired_without_a_startup_provider_call_or_secret_exposure():
    settings = Settings(_env_file=None, llm_api_key='STARTUP_CREDENTIAL_SENTINEL',
        llm_base_url='https://mock.invalid/v1', llm_model='fixture')
    app = create_app(settings, ProbeDatabase())
    with TestClient(app) as client:
        assert app.state.model_runtime.config.model == 'fixture'
        assert app.state.run_recorder is app.state.model_runtime.recorder
        response = client.get('/api/v1/system')
        assert response.json()['phase'] == 'T040'
        assert 'STARTUP_CREDENTIAL_SENTINEL' not in response.text


def test_unhandled_errors_are_sanitized_and_correlatable():
    app = create_app(Settings(_env_file=None), ProbeDatabase())

    @app.get('/test-only-error')
    async def fail():
        raise RuntimeError('PRIVATE_CREDENTIAL_OR_PROVIDER_PAYLOAD')

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get('/test-only-error')
        assert response.status_code == 500
        assert response.json()['code'] == 'INTERNAL_ERROR'
        assert response.json()['request_id']
        assert response.headers['X-Request-ID'] == response.json()['request_id']
        assert 'PRIVATE_CREDENTIAL_OR_PROVIDER_PAYLOAD' not in response.text
