from copy import deepcopy
from datetime import datetime, timezone
import json
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from apps.api.app.settings import ROOT
from apps.api.app.storage.models import User, ContentVersion, TrialSessionRecord, EventCursor
from apps.api.app.storage.seed import load_bundle, import_bundle, digest
from apps.api.app.runtime.records import MemoryRunStore, RunRecorder, RunContext
from apps.api.app.runtime.tools import authorized_trial_material_tool
from apps.api.app.runtime.config import RuntimeFailure
from apps.api.app.errors import ApiFailure


def headers(user='student-1', **extra):
    return {'Cookie':'law_session=fixture-'+user, **extra}


@pytest.fixture
def access_client(api_client):
    client, connection, app, settings = api_client
    with Session(connection) as session, session.begin():
        import_bundle(session, load_bundle(ROOT/'content/seed'))
        guide = session.get(ContentVersion, ('teacher_guide', 'C001.guide', 1))
        guide.payload = {**guide.payload, 'accepted_paths': ['TEACHER_GUIDE_SENTINEL']}
        guide.checksum = digest(guide.payload)
        rubric = session.get(ContentVersion, ('rubric', 'RUBRIC.defender', 1))
        payload = deepcopy(rubric.payload)
        payload['criteria'][0]['anchors']['4'] = 'RUBRIC_PRIVATE_SENTINEL'
        rubric.payload, rubric.checksum = payload, digest(payload)
        for role in ['judge', 'prosecutor', 'defender', 'witness']:
            card = session.get(ContentVersion, ('role_card', f'C001.{role}', 1))
            payload = deepcopy(card.payload)
            payload['instructions'] = role.upper()+'_PRIVATE_SENTINEL'
            payload['private_materials'][0]['text'] = role.upper()+'_NOTE_SENTINEL'
            card.payload, card.checksum = payload, digest(payload)
    return client, connection, app, settings


def publish_fixture(connection):
    """Only this test's isolated schema receives synthetic publication markers."""
    with Session(connection) as session, session.begin():
        rows = session.scalars(select(ContentVersion).where(
            ContentVersion.id.in_(['C001', 'C001.trial', 'C001.judge', 'C001.prosecutor', 'C001.defender', 'C001.witness']))).all()
        for row in rows:
            row.status = 'published'
            payload = deepcopy(row.payload)
            if 'review' in payload:
                payload['review'] = {'status': 'published', 'reviewer_id': 'teacher-1', 'reviewed_at': datetime.now(timezone.utc).isoformat()}
            if row.kind == 'trial_package': payload['public_material_ids'] = ['C001.M1']
            row.payload, row.checksum = payload, digest(payload)


def trial(connection, mode='student_defender', owner='student-1'):
    publish_fixture(connection)
    with Session(connection) as session, session.begin():
        row = TrialSessionRecord(id=uuid4(), owner_id=owner, package_id='C001.trial', package_version=1,
            mode=mode, student_role={'observe': None, 'student_defender': 'defender', 'student_prosecutor': 'prosecutor'}[mode], manifest={})
        session.add(row)
        id = row.id
    return str(id)


def test_identity_is_database_mapped_and_internal_actor_not_selectable(access_client):
    client, _, _, _ = access_client
    response = client.get('/api/v1/identity', headers=headers(**{'X-Role': 'teacher', 'X-Evaluator': 'true'}))
    assert response.status_code == 200 and response.json()['role'] == 'student'
    assert 'content.teacher_private' not in response.json()['permissions']
    assert client.get('/api/v1/identity', headers=headers('evaluator')).status_code == 401
    assert client.get('/api/v1/identity').status_code == 401
    assert client.get('/api/v1/identity?role=teacher', headers=headers()).status_code == 422


def test_identity_choices_exclude_disabled_users_and_private_configuration(access_client):
    client, connection, _, _ = access_client
    with Session(connection) as session, session.begin(): session.get(User, 'student-2').active = False
    response = client.get('/api/v1/dev/identities')
    assert response.status_code == 404
    assert 'student-2' not in response.text
    assert client.get('/api/v1/identity', headers=headers('student-2')).status_code == 401


@pytest.mark.parametrize('user', ['student-1', 'project_owner'])
@pytest.mark.parametrize('path', ['/admin/content', '/admin/content/C001.guide', '/admin/content/RUBRIC.defender'])
def test_non_teacher_cannot_read_private_content(access_client, user, path):
    client, _, _, _ = access_client
    response = client.get('/api/v1'+path, headers=headers(user))
    assert response.status_code == 403 and response.json()['code'] == 'FORBIDDEN'
    assert 'SENTINEL' not in response.text


def test_drafts_never_enter_case_catalog_or_public_package(access_client):
    client, _, _, _ = access_client
    for user in ['student-1', 'teacher-1']:
        assert client.get('/api/v1/cases', headers=headers(user)).json()['items'] == []
        assert client.get('/api/v1/cases/C001/versions/1', headers=headers(user)).status_code == 404
        assert client.get('/api/v1/trial-packages/C001.trial/versions/1', headers=headers(user)).status_code == 404


def test_teacher_preview_shows_reference_and_rubric_but_not_role_notes(access_client):
    client, _, _, _ = access_client
    items = client.get('/api/v1/admin/content', headers=headers('teacher-1')).json()['items']
    assert len(items) == 18
    assert all(i['kind'] != 'role_card' for i in items)
    guide = client.get('/api/v1/admin/content/C001.guide?kind=teacher_guide&version=1', headers=headers('teacher-1'))
    rubric = client.get('/api/v1/admin/content/RUBRIC.defender', headers=headers('teacher-1'))
    assert guide.status_code == rubric.status_code == 200
    assert 'TEACHER_GUIDE_SENTINEL' in guide.text and 'RUBRIC_PRIVATE_SENTINEL' in rubric.text
    assert client.get('/api/v1/admin/content/C001.prosecutor?kind=role_card', headers=headers('teacher-1')).status_code == 404
    assert all(i['status'] != 'published' for i in items)


def test_published_case_and_package_are_explicit_public_projections(access_client):
    client, connection, _, _ = access_client
    publish_fixture(connection)
    cases = client.get('/api/v1/cases', headers=headers()).json()['items']
    assert len(cases) == 1 and cases[0]['ref']['id'] == 'C001'
    case = client.get('/api/v1/cases/C001/versions/1', headers=headers())
    package = client.get('/api/v1/trial-packages/C001.trial/versions/1', headers=headers())
    assert case.status_code == package.status_code == 200
    assert set(package.json()) == {'package', 'case', 'review_status', 'public_material_ids'}
    assert 'PRIVATE_SENTINEL' not in case.text + package.text
    assert 'TEACHER_GUIDE_SENTINEL' not in case.text + package.text
    assert client.get('/api/v1/cases/C001.guide/versions/1', headers=headers()).status_code == 404


@pytest.mark.parametrize('mode,role', [('observe', None), ('student_defender', 'defender'), ('student_prosecutor', 'prosecutor')])
def test_material_bundle_only_contains_frozen_public_and_assigned_role(access_client, mode, role):
    client, connection, _, _ = access_client
    id = trial(connection, mode)
    response = client.get(f'/api/v1/trials/{id}/materials', headers=headers())
    assert response.status_code == 200
    view = response.json()
    assert view['role'] == role and [m['id'] for m in view['public_materials']] == ['C001.M1']
    assert len(view['role_materials']) == (1 if role else 0)
    assert view['role_instructions'] == (role.upper()+'_PRIVATE_SENTINEL' if role else None)
    for other in {'judge', 'prosecutor', 'defender', 'witness'} - {role}:
        assert other.upper()+'_PRIVATE_SENTINEL' not in response.text
        assert other.upper()+'_NOTE_SENTINEL' not in response.text
    assert 'TEACHER_GUIDE_SENTINEL' not in response.text and 'RUBRIC_PRIVATE_SENTINEL' not in response.text


def test_teacher_does_not_implicitly_read_other_session_or_roles(access_client):
    client, connection, _, _ = access_client
    id = trial(connection)
    assert client.get(f'/api/v1/trials/{id}/materials', headers=headers('teacher-1')).status_code == 404
    own = trial(connection, 'observe', 'teacher-1')
    response = client.get(f'/api/v1/trials/{own}/materials', headers=headers('teacher-1'))
    assert response.status_code == 200 and response.json()['role_materials'] == []
    assert 'SENTINEL' not in response.text


@pytest.mark.parametrize('material_id', ['C001.prosecutor.note', 'C001.M2', 'C001.guide', 'unknown'])
def test_direct_material_guessing_does_not_bypass_scope(access_client, material_id):
    client, connection, _, _ = access_client
    id = trial(connection)
    response = client.get(f'/api/v1/trials/{id}/materials/{material_id}', headers=headers())
    assert response.status_code == 404 and 'SENTINEL' not in response.text


def test_role_queries_and_headers_cannot_change_assigned_materials(access_client):
    client, connection, _, _ = access_client
    id = trial(connection)
    assert client.get(f'/api/v1/trials/{id}/materials?role=prosecutor', headers=headers()).status_code == 422
    response = client.get(f'/api/v1/trials/{id}/materials', headers=headers(**{'X-Role': 'prosecutor', 'X-Evaluator': 'true'}))
    assert response.json()['role'] == 'defender'
    assert 'PROSECUTOR_NOTE_SENTINEL' not in response.text


def test_training_does_not_follow_newer_content_versions(access_client):
    client, connection, _, _ = access_client
    id = trial(connection)
    with Session(connection) as session, session.begin():
        old = session.get(ContentVersion, ('case', 'C001', 1))
        payload = deepcopy(old.payload)
        payload['ref']['version'] = 2
        payload['background'] = 'FUTURE_VERSION_SENTINEL'
        session.add(ContentVersion(kind='case', id='C001', version=2, status='published', access_scope='public',
            payload=payload, checksum=digest(payload)))
    response = client.get(f'/api/v1/trials/{id}/materials', headers=headers())
    assert response.status_code == 200 and response.json()['case']['version'] == 1
    assert 'FUTURE_VERSION_SENTINEL' not in response.text


def test_archived_frozen_content_remains_readable_for_its_owner(access_client):
    client, connection, _, _ = access_client
    id = trial(connection)
    with Session(connection) as session, session.begin():
        for key in [('case', 'C001', 1), ('trial_package', 'C001.trial', 1), ('role_card', 'C001.defender', 1)]:
            row = session.get(ContentVersion, key)
            row.status = 'archived'
            payload = deepcopy(row.payload)
            if 'review' in payload: payload['review']['status'] = 'archived'
            row.payload, row.checksum = payload, digest(payload)
    assert client.get('/api/v1/cases', headers=headers()).json()['items'] == []
    assert client.get(f'/api/v1/trials/{id}/materials', headers=headers()).status_code == 200


def test_role_case_mismatch_fails_without_private_payload(access_client):
    client, connection, _, _ = access_client
    id = trial(connection)
    with Session(connection) as session, session.begin():
        row = session.get(ContentVersion, ('role_card', 'C001.defender', 1))
        payload = deepcopy(row.payload)
        payload['case']['id'] = 'C002'
        row.payload, row.checksum = payload, digest(payload)
    response = client.get(f'/api/v1/trials/{id}/materials', headers=headers())
    assert response.status_code == 500 and 'SENTINEL' not in response.text


def test_database_role_changes_are_rechecked_for_every_preview(access_client):
    client, connection, _, _ = access_client
    assert client.get('/api/v1/admin/content', headers=headers('teacher-1')).status_code == 200
    with Session(connection) as session, session.begin():
        user = session.get(User, 'teacher-1')
        user.role, user.auth_version = 'student', user.auth_version+1
    assert client.get('/api/v1/admin/content', headers=headers('teacher-1')).status_code == 403


def test_auth_version_revokes_cursors_and_active_stream_positions(access_client):
    client, connection, app, _ = access_client
    created = client.post('/api/v1/dev/interaction-sessions', headers=headers(**{'Idempotency-Key': 'identity-revoke-key'}), json={}).json()
    id = UUID(created['session_id'])
    view = client.get('/api/v1/dev/interaction-sessions/'+str(id), headers=headers()).json()
    service = app.state.session_service
    position = client.portal.call(service.open_stream, 'student-1', id, view['cursor'])
    with Session(connection) as session, session.begin(): session.get(User, 'student-1').auth_version += 1
    response = client.get(created['events_url'], headers=headers(**{'Last-Event-ID': view['cursor']}))
    assert response.status_code == 410
    with pytest.raises(ApiFailure) as caught: client.portal.call(service.read_events, 'student-1', id, position)
    assert caught.value.status == 410


def test_both_native_tool_adapters_apply_live_authorization(access_client):
    client, connection, app, _ = access_client
    id = trial(connection)
    sink = MemoryRunStore()
    tool = authorized_trial_material_tool(app.state.access_service, 'student-1', UUID(id), RunRecorder(sink))
    context = RunContext()
    async def invoke():
        result = await tool.langchain(context).ainvoke({'material_id': 'C001.defender.note'})
        assert result['material']['text'] == 'DEFENDER_NOTE_SENTINEL'
        native = await tool.agentscope(context)(material_id='C001.prosecutor.note')
        assert 'TOOL_REFERENCE_NOT_ALLOWED' in native.content[0].text
    client.portal.call(invoke)
    with Session(connection) as session, session.begin(): session.get(User, 'student-1').active = False
    async def revoked():
        with pytest.raises(RuntimeFailure, match='TOOL_REFERENCE_NOT_ALLOWED'):
            await tool.invoke({'material_id': 'C001.defender.note'}, context)
    client.portal.call(revoked)
    assert 'NOTE_SENTINEL' not in json.dumps(list(sink.rows.values()), default=str)


def test_auth_versions_must_be_positive(access_client):
    _, connection, _, _ = access_client
    with pytest.raises(IntegrityError):
        with Session(connection) as session, session.begin():
            session.get(User, 'student-1').auth_version = 0
            session.flush()


def test_runtime_schema_declares_identity_security(access_client):
    client, _, _, _ = access_client
    schema = client.get('/openapi.json').json()
    assert schema['components']['securitySchemes']['AccountSession']['name'] == 'law_session'
    for path in ['/api/v1/cases', '/api/v1/admin/content', '/api/v1/trials/{session_id}/materials', '/api/v1/dev/interaction-sessions/{session_id}/events']:
        assert schema['paths'][path]['get']['security'] == [{'AccountSession': []}]
    response = client.get('/api/v1/admin/content', headers=headers('teacher-1'))
    assert response.headers['Cache-Control'] == 'no-store'
    assert 'Cookie' in response.headers['Vary']
