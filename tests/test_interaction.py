import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.requests import Request

from apps.api.app.main import create_app
from apps.api.app.storage.models import User, InteractionSession, InteractionEvent, InteractionCommand, EventCursor
from apps.api.app.interaction.service import ApiFailure
from apps.api.app.interaction.routes import events

BASE = '/api/v1/dev/interaction-sessions'


@pytest.fixture
def interaction_client(api_client):
    return api_client


def headers(key=None, user='student-1'):
    return {'Cookie':'law_session=fixture-'+user, **({'Idempotency-Key': key} if key else {})}


def create(client, key='create-session-1', user='student-1'):
    result = client.post(BASE, headers=headers(key, user), json={})
    assert result.status_code == 202, result.text
    return result.json()


def snapshot(client, id, user='student-1'):
    response = client.get(f'{BASE}/{id}', headers=headers(user=user))
    assert response.status_code == 200, response.text
    return response.json()


def control(client, id, revision, operation, key=None):
    return client.post(f'{BASE}/{id}/control', headers=headers(key or str(uuid4())),
        json={'expected_revision': revision, 'operation': operation})


def submit(client, id, revision, question='Q1', key=None, cannot=False):
    return client.post(f'{BASE}/{id}/inputs', headers=headers(key or str(uuid4())), json={
        'expected_revision': revision, 'answers': {} if cannot else {question: 'PRIVATE_INPUT_SENTINEL'},
        'cannot_answer': [question] if cannot else []})


def count(connection, model):
    value = connection.scalar(select(func.count()).select_from(model))
    connection.commit()
    return value


def test_create_replay_and_snapshot_are_persistent(interaction_client):
    client, connection, _, _ = interaction_client
    first = create(client)
    assert create(client) == first
    view = snapshot(client, first['session_id'])
    assert view['status'] == 'waiting_input' and view['pending_questions'][0]['id'] == 'Q1'
    assert count(connection, InteractionSession) == 1
    assert count(connection, InteractionCommand) == 1
    assert count(connection, InteractionEvent) == 2


@pytest.mark.parametrize('case,status,code', [
    ('no_identity', 401, 'UNAUTHENTICATED'), ('unknown_identity', 401, 'UNAUTHENTICATED'),
    ('no_key', 422, 'VALIDATION_ERROR'), ('short_key', 422, 'VALIDATION_ERROR'),
    ('self_reported_owner', 422, 'VALIDATION_ERROR'),
])
def test_invalid_create_requests_have_safe_errors(interaction_client, case, status, code):
    client, connection, _, _ = interaction_client
    values = headers('create-invalid-1')
    body = {}
    if case == 'no_identity': values.pop('Cookie')
    elif case == 'unknown_identity': values['Cookie'] = 'law_session=unknown'
    elif case == 'no_key': values.pop('Idempotency-Key')
    elif case == 'short_key': values['Idempotency-Key'] = 'short'
    else: body['owner_id'] = 'teacher-1'
    response = client.post(BASE, headers=values, json=body)
    assert response.status_code == status and response.json()['code'] == code
    assert response.headers['X-Request-ID'] == response.json()['request_id']
    assert count(connection, InteractionSession) == 0


def test_idempotency_conflict_and_replay_precedes_revision(interaction_client):
    client, connection, _, _ = interaction_client
    id = create(client)['session_id']
    conflict = client.post(BASE, headers=headers('create-session-1'), json={'label': 'different'})
    assert conflict.status_code == 409 and conflict.json()['code'] == 'IDEMPOTENCY_CONFLICT'
    accepted = submit(client, id, 1, key='input-first-key')
    assert accepted.status_code == 202
    assert submit(client, id, 1, key='input-first-key').json() == accepted.json()
    stale = submit(client, id, 1)
    assert stale.status_code == 409 and stale.json()['code'] == 'VERSION_CONFLICT'
    view = snapshot(client, id)
    assert len(view['submissions']) == 1 and view['pending_questions'][0]['id'] == 'Q2'
    assert 'PRIVATE_INPUT_SENTINEL' not in str(view['history'])
    assert count(connection, InteractionCommand) == 2
    assert count(connection, InteractionEvent) == 4


def test_question_validation_and_cannot_answer_finish(interaction_client):
    client, _, _, _ = interaction_client
    id = create(client)['session_id']
    response = submit(client, id, 1, question='Q2')
    assert response.status_code == 422 and response.json()['code'] == 'UNKNOWN_REFERENCE'
    assert submit(client, id, 1, cannot=True).status_code == 202
    assert submit(client, id, 2, question='Q2', cannot=True).status_code == 202
    view = snapshot(client, id)
    assert view['status'] == 'completed' and view['pending_questions'] == []
    assert all(value['cannot_answer'] and value['answer'] is None for value in view['submissions'])
    assert submit(client, id, 3).json()['code'] == 'INVALID_STATE'


def test_pause_continue_cancel_and_replay(interaction_client):
    client, _, _, _ = interaction_client
    id = create(client)['session_id']
    assert control(client, id, 1, 'pause').status_code == 202
    view = snapshot(client, id)
    assert view['status'] == 'paused' and view['generation'] == 1 and view['pending_questions'][0]['id'] == 'Q1'
    assert submit(client, id, 2).json()['code'] == 'INVALID_STATE'
    assert control(client, id, 2, 'continue').status_code == 202
    assert snapshot(client, id)['generation'] == 2
    assert submit(client, id, 3).status_code == 202
    cancelled = control(client, id, 4, 'cancel', 'cancel-first-key')
    assert cancelled.status_code == 202
    assert control(client, id, 4, 'cancel', 'cancel-first-key').json() == cancelled.json()
    assert control(client, id, 5, 'continue').json()['code'] == 'INVALID_STATE'
    assert snapshot(client, id)['status'] == 'cancelled'


def test_other_identity_cannot_read_write_or_open_stream(interaction_client):
    client, _, _, _ = interaction_client
    id = create(client)['session_id']
    for path in [f'/{id}', f'/{id}/events']:
        response = client.get(BASE+path, headers=headers(user='student-2'))
        assert response.status_code == 404
    response = client.post(f'{BASE}/{id}/control', headers=headers('other-user-key', 'teacher-1'),
        json={'expected_revision': 1, 'operation': 'cancel'})
    assert response.status_code == 404
    assert client.get(f'{BASE}/{id}/events').status_code == 401


def test_sse_replay_filters_private_events_and_never_reexecutes(interaction_client):
    client, connection, app, _ = interaction_client
    id = create(client)['session_id']
    before = snapshot(client, id)
    with Session(connection) as session, session.begin():
        row = session.get(InteractionSession, UUID(id))
        app.state.session_service.append_event(session, row, 'status.changed', 'TEACHER_PRIVATE_SENTINEL', scope='teacher_private')
        app.state.session_service.append_event(session, row, 'status.changed', 'ROLE_PRIVATE_SENTINEL', scope='role_private', role='prosecutor')
        app.state.session_service.append_event(session, row, 'status.changed', 'PUBLIC_REPLAY_MARKER')
    assert control(client, id, 1, 'cancel').status_code == 202
    response = client.get(f'{BASE}/{id}/events', headers={**headers(), 'Last-Event-ID': before['cursor']})
    assert response.status_code == 200 and response.headers['content-type'].startswith('text/event-stream')
    assert 'PUBLIC_REPLAY_MARKER' in response.text and '会话已取消' in response.text
    assert 'PRIVATE_SENTINEL' not in response.text and 'sequence' not in response.text
    assert response.text.count('event: status.changed') == 2
    assert count(connection, InteractionCommand) == 2
    view = snapshot(client, id)
    end = client.get(f'{BASE}/{id}/events', headers={**headers(), 'Last-Event-ID': view['cursor']})
    assert 'event:' not in end.text


@pytest.mark.parametrize('case', ['unknown', 'malformed', 'expired', 'wrong_session', 'scope_changed'])
def test_invalid_cursors_return_410_before_stream_starts(interaction_client, case):
    client, connection, _, _ = interaction_client
    id = create(client)['session_id']
    cursor = snapshot(client, id)['cursor']
    if case == 'unknown': cursor = str(uuid4())
    elif case == 'malformed': cursor = 'not-a-cursor'
    elif case == 'wrong_session': cursor = snapshot(client, create(client, 'another-session-key')['session_id'])['cursor']
    else:
        with Session(connection) as session, session.begin():
            if case == 'expired':
                session.get(EventCursor, UUID(cursor)).expires_at = datetime.now(timezone.utc)-timedelta(seconds=1)
            else:
                session.get(InteractionSession, UUID(id)).access_version += 1
    response = client.get(f'{BASE}/{id}/events', headers={**headers(), 'Last-Event-ID': cursor})
    assert response.status_code == 410 and response.json()['code'] == 'EVENT_CURSOR_EXPIRED'
    assert response.headers['content-type'].startswith('application/json')


def test_failed_event_write_rolls_back_input_state_and_command(interaction_client, monkeypatch):
    client, connection, app, _ = interaction_client
    id = create(client)['session_id']
    service = app.state.session_service
    original = service.append_event
    def fail(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError('PRIVATE_DATABASE_ERROR_SENTINEL')
    monkeypatch.setattr(service, 'append_event', fail)
    response = submit(client, id, 1)
    assert response.status_code == 500 and 'PRIVATE_DATABASE_ERROR_SENTINEL' not in response.text
    view = snapshot(client, id)
    assert view['revision'] == 1 and view['submissions'] == []
    assert count(connection, InteractionEvent) == 2
    assert count(connection, InteractionCommand) == 1


def test_concurrent_same_key_creates_only_one_session(interaction_client):
    client, connection, _, _ = interaction_client
    barrier = Barrier(2)
    def invoke():
        barrier.wait()
        return create(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = list(pool.map(lambda _: invoke(), range(2)))
    assert a == b
    assert count(connection, InteractionSession) == 1
    assert count(connection, InteractionEvent) == 2


def test_concurrent_different_keys_accept_one_revision(interaction_client):
    client, connection, _, _ = interaction_client
    id = create(client)['session_id']
    barrier = Barrier(2)
    def invoke(index):
        barrier.wait()
        return submit(client, id, 1, key=f'concurrent-key-{index}').status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(invoke, range(2)))
    assert sorted(statuses) == [202, 409]
    assert count(connection, InteractionEvent) == 4
    assert count(connection, InteractionCommand) == 2


def test_new_application_reads_saved_wait_and_submissions(interaction_client):
    client, _, _, settings = interaction_client
    id = create(client)['session_id']
    assert submit(client, id, 1).status_code == 202
    with TestClient(create_app(settings), backend_options={'loop_factory': asyncio.SelectorEventLoop}) as other:
        view = snapshot(other, id)
        assert view['status'] == 'waiting_input' and view['pending_questions'][0]['id'] == 'Q2'
        assert view['submissions'][0]['answer'] == 'PRIVATE_INPUT_SENTINEL'
        assert submit(other, id, 2, question='Q2', cannot=True).status_code == 202
    assert snapshot(client, id)['status'] == 'completed'


def test_late_worker_result_cannot_publish_after_cancel(interaction_client):
    client, connection, app, _ = interaction_client
    id = create(client)['session_id']
    with Session(connection) as session, session.begin():
        session.get(InteractionSession, UUID(id)).status = 'running'
    assert control(client, id, 1, 'cancel').status_code == 202
    assert not client.portal.call(app.state.session_service.commit_worker_result, UUID(id), 1, 0, 'LATE_PRIVATE_SENTINEL')
    assert 'LATE_PRIVATE_SENTINEL' not in str(snapshot(client, id))
    assert count(connection, InteractionEvent) == 3


def test_worker_generation_guard_and_valid_completion(interaction_client):
    client, connection, app, _ = interaction_client
    id = create(client)['session_id']
    with Session(connection) as session, session.begin():
        row = session.get(InteractionSession, UUID(id))
        row.status, row.generation = 'running', 1
    method = app.state.session_service.commit_worker_result
    assert not client.portal.call(method, UUID(id), 1, 0, 'STALE_RESULT_SENTINEL')
    assert client.portal.call(method, UUID(id), 1, 1, '有效的内部测试结果')
    view = snapshot(client, id)
    assert view['status'] == 'completed' and view['revision'] == 2
    assert 'STALE_RESULT_SENTINEL' not in str(view)


@pytest.mark.parametrize('case', ['user_revoked', 'scope_changed'])
def test_active_stream_rechecks_permission_on_next_poll(interaction_client, case):
    client, connection, app, _ = interaction_client
    id = create(client)['session_id']
    service = app.state.session_service
    position = client.portal.call(service.open_stream, 'student-1', UUID(id), None)
    with Session(connection) as session, session.begin():
        if case == 'user_revoked': session.get(User, 'student-1').active = False
        else: session.get(InteractionSession, UUID(id)).access_version += 1
    with pytest.raises(ApiFailure) as caught:
        client.portal.call(service.read_events, 'student-1', UUID(id), position)
    assert caught.value.status == (401 if case == 'user_revoked' else 410)


@pytest.mark.parametrize('kind', ['analysis', 'trial'])
def test_domain_channel_requires_real_business_binding(interaction_client, kind):
    _, connection, _, _ = interaction_client
    with pytest.raises(IntegrityError):
        with Session(connection) as session, session.begin():
            session.add(InteractionSession(owner_id='student-1', kind=kind, label='invalid fixture'))
            session.flush()


def test_heartbeat_disconnect_leaves_waiting_session_usable(interaction_client):
    client, _, app, _ = interaction_client
    id = create(client)['session_id']
    cursor = snapshot(client, id)['cursor']
    async def check():
        async def receive():
            return {'type': 'http.request', 'body': b'', 'more_body': False}
        request = Request({'type': 'http', 'method': 'GET', 'path': '/', 'headers': [], 'app': app,
            'state': {'request_id': uuid4()}}, receive)
        response = await events(UUID(id), request, 'student-1', cursor)
        assert await anext(response.body_iterator) == ': connected\n\n'
        assert await asyncio.wait_for(anext(response.body_iterator), timeout=1) == ': heartbeat\n\n'
        await response.body_iterator.aclose()
    client.portal.call(check)
    assert snapshot(client, id)['status'] == 'waiting_input'
    assert submit(client, id, 1).status_code == 202
