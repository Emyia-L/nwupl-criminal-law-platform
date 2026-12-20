"""Real PostgreSQL checks, confined to a newly allocated schema for every test."""
from copy import deepcopy
import asyncio
from dataclasses import replace
import json
import shutil
import subprocess
import sys

import pytest
from alembic import command
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.engine import make_url
from pydantic import SecretStr

from apps.api.app.settings import ROOT, Settings
from apps.api.app.database import Database
from apps.api.app.storage.models import (
    Base, User, ContentVersion, SourceSpanRecord, MaterialRecord, ImportRun,
    AnalysisSessionRecord, AnalysisRevisionRecord, TrialSessionRecord,
    TrialEventRecord, TrialCheckpointRecord, RoleSnapshotRecord,
    EvaluationRecord, EvaluationEvidenceRecord, LearningRecordRow, AcceptanceRecord,
)
from apps.api.app.storage.seed import load_bundle, import_bundle, read, Record, SeedConflict


def seed(connection):
    bundle = load_bundle(ROOT / 'content/seed')
    with Session(connection) as session, session.begin():
        result = import_bundle(session, bundle, read(ROOT / 'content/reviews/T004-owner-acceptance.json'))
    return bundle, result


def count(connection, model):
    return connection.scalar(select(func.count()).select_from(model))


def trial(session):
    row = TrialSessionRecord(owner_id='student-1', package_id='C001.trial',
        package_version=1, mode='observe', manifest={'test_fixture': True})
    session.add(row)
    session.flush()
    return row


def event(session, trial_id, sequence=1):
    row = TrialEventRecord(session_id=trial_id, sequence=sequence, revision=0,
        generation=0, access_scope='public', payload={'test_fixture': True})
    session.add(row)
    session.flush()
    return row


def evaluation(session, trial_id):
    row = EvaluationRecord(trial_id=trial_id, rubric_id='RUBRIC.prosecutor',
        rubric_version=1, payload={'test_fixture': True})
    session.add(row)
    session.flush()
    return row


def test_migration_upgrade_downgrade_and_metadata(database):
    connection, config = database
    expected = set(Base.metadata.tables)
    assert len(expected) == 42
    assert set(inspect(connection).get_table_names()) == expected | {'alembic_version'}
    connection.commit()
    command.upgrade(config, 'head')
    command.check(config)
    connection.commit()
    command.downgrade(config, 'base')
    connection.commit()
    assert set(inspect(connection).get_table_names()) == {'alembic_version'}
    connection.commit()
    command.upgrade(config, 'head')
    connection.commit()
    assert set(inspect(connection).get_table_names()) == expected | {'alembic_version'}


def test_seed_repeat_preserves_versions_and_visibility(database):
    connection, _ = database
    bundle, result = seed(connection)
    assert result == dict(inserted=32, unchanged=0, published=0, spans=5,
        materials=22, content_links=55, citation_links=12)
    with Session(connection) as session, session.begin():
        repeated = import_bundle(session, bundle)
        assert repeated['inserted'] == 0 and repeated['unchanged'] == 32
        assert session.scalar(select(func.count()).select_from(ContentVersion)) == 32
        cards = session.scalars(select(ContentVersion).where(ContentVersion.kind == 'role_card')).all()
        assert len(cards) == 12 and all(row.access_scope == 'role_private' and row.owner_role for row in cards)
        assert session.scalar(select(func.count()).select_from(ContentVersion).where(ContentVersion.status == 'published')) == 0
        acceptance = session.get(AcceptanceRecord, 'T004.owner.2026-12-09')
        assert acceptance.payload['professional_teacher_signoff'] is False
        assert acceptance.payload['publication_performed'] is False
    assert count(connection, ImportRun) == 2


def test_api_transaction_commits_and_rolls_back(database):
    connection, _ = database
    schema = connection.scalar(text('SELECT current_schema()'))
    connection.commit()
    settings = Settings()
    url = make_url(settings.database_url.get_secret_value()).update_query_dict({'options': f'-csearch_path={schema}'})
    settings = settings.model_copy(update={'database_url': SecretStr(url.render_as_string(hide_password=False))})

    async def exercise():
        db = Database(settings)
        try:
            async with db.transaction() as session:
                session.add(User(id='committed', display_name='fixture', role='student'))
            with pytest.raises(RuntimeError, match='rollback fixture'):
                async with db.transaction() as session:
                    session.add(User(id='rolled-back', display_name='fixture', role='student'))
                    await session.flush()
                    raise RuntimeError('rollback fixture')
        finally:
            await db.close()

    # psycopg async connections on Windows require a selector event loop.
    loop_factory = asyncio.SelectorEventLoop if sys.platform == 'win32' else asyncio.new_event_loop
    with asyncio.Runner(loop_factory=loop_factory) as runner:
        runner.run(exercise())
    with Session(connection) as session:
        assert session.get(User, 'committed') is not None
        assert session.get(User, 'rolled-back') is None


def test_version_conflict_rolls_back_earlier_inserts(database):
    connection, _ = database
    bundle, _ = seed(connection)
    changed = deepcopy(bundle)
    # A crime sorts before a source; autoflush makes the new row reach PostgreSQL first.
    new = Record('crime', 'CR_NEW', 1, 'draft', 'public', None, {'test_fixture': True})
    changed.records[new.key] = new
    old = changed.records[('source', 'CL264', 1)]
    changed.records[old.key] = replace(old, payload={**old.payload, 'title': 'modified fixture'})
    with pytest.raises(SeedConflict, match='CONTENT_VERSION_CONFLICT'):
        with Session(connection) as session, session.begin():
            import_bundle(session, changed)
    assert count(connection, ContentVersion) == 32
    assert count(connection, ImportRun) == 1
    with Session(connection) as session:
        assert session.get(ContentVersion, new.key) is None
        assert session.get(ContentVersion, old.key).payload == old.payload


def test_projection_conflict_rolls_back(database):
    connection, _ = database
    bundle, _ = seed(connection)
    changed = deepcopy(bundle)
    changed.spans[0]['text'] = 'conflicting fixture text'
    with pytest.raises(SeedConflict, match='EXISTING_PROJECTION_CONFLICT'):
        with Session(connection) as session, session.begin():
            import_bundle(session, changed)
    assert count(connection, SourceSpanRecord) == 5
    assert count(connection, ImportRun) == 1


def test_bad_references_rejected_before_import(tmp_path):
    target = tmp_path / 'seed'
    shutil.copytree(ROOT / 'content/seed', target)
    path = target / 'cases/C001/trial_package.json'
    payload = read(path)
    payload['source_refs'][0]['id'] = 'MISSING_SOURCE'
    path.write_text(json.dumps(payload), encoding='utf-8')
    with pytest.raises(SeedConflict, match='DANGLING_CONTENT_REFERENCE'):
        load_bundle(target)


def test_cli_validation_does_not_echo_private_input(tmp_path):
    target = tmp_path / 'seed'
    shutil.copytree(ROOT / 'content/seed', target)
    path = target / 'cases/C001/teacher_private.json'
    payload = read(path)
    payload['unexpected_private_field'] = 'PRIVATE_SENTINEL_DO_NOT_LOG'
    path.write_text(json.dumps(payload), encoding='utf-8')
    result = subprocess.run([sys.executable, '-m', 'tools.import_seed', '--path', str(target), '--dry-run'],
        cwd=ROOT, capture_output=True, text=True, encoding='utf-8')
    assert result.returncode == 1
    assert json.loads(result.stdout)['code'] == 'ValidationError'
    assert 'PRIVATE_SENTINEL' not in result.stdout + result.stderr


def test_sessions_snapshots_evaluations_and_learning_persist(database):
    connection, _ = database
    seed(connection)
    with Session(connection) as session, session.begin():
        analysis = AnalysisSessionRecord(owner_id='student-1', case_id='C001', case_version=1, manifest={})
        session.add(analysis)
        session.flush()
        session.add(AnalysisRevisionRecord(id='A001', version=1, session_id=analysis.id, payload={}))
        session.flush()
        session.add(AnalysisRevisionRecord(id='A001', version=2, session_id=analysis.id,
            parent_id='A001', parent_version=1, payload={}))
        training = trial(session)
        speech = event(session, training.id)
        checkpoint = TrialCheckpointRecord(session_id=training.id, last_event_id=speech.id, controller_state={})
        session.add(checkpoint)
        session.flush()
        session.add(RoleSnapshotRecord(checkpoint_id=checkpoint.id, role='judge', agent_state={}))
        score = evaluation(session, training.id)
        session.add(EvaluationEvidenceRecord(evaluation_id=score.id, event_id=speech.id, trial_id=training.id))
        session.add(LearningRecordRow(owner_id='student-1', activity='trial', target_kind='case',
            target_id='C001', target_version=1, trial_id=training.id, payload={}))
    for model in [AnalysisSessionRecord, TrialSessionRecord, TrialEventRecord, TrialCheckpointRecord,
                  RoleSnapshotRecord, EvaluationRecord, EvaluationEvidenceRecord, LearningRecordRow]:
        assert count(connection, model) == 1
    assert count(connection, AnalysisRevisionRecord) == 2


@pytest.mark.parametrize('failure', ['event_sequence', 'checkpoint_session', 'evidence_session',
                                   'missing_owner', 'missing_case', 'private_role', 'waiting_role'])
def test_database_rejects_invalid_relationships(database, failure):
    connection, _ = database
    seed(connection)
    with pytest.raises(IntegrityError):
        with Session(connection) as session, session.begin():
            if failure in {'missing_owner', 'missing_case'}:
                session.add(AnalysisSessionRecord(owner_id='unknown' if failure == 'missing_owner' else 'student-1',
                    case_id='unknown' if failure == 'missing_case' else 'C001', case_version=1, manifest={}))
            elif failure == 'private_role':
                row = session.scalars(select(MaterialRecord).where(MaterialRecord.access_scope == 'role_private')).first()
                row.owner_role = None
            elif failure == 'waiting_role':
                row = trial(session)
                row.status = 'waiting_input'
            else:
                a, b = trial(session), trial(session)
                speech = event(session, a.id)
                if failure == 'event_sequence':
                    event(session, a.id, 1)
                elif failure == 'checkpoint_session':
                    session.add(TrialCheckpointRecord(session_id=b.id, last_event_id=speech.id, controller_state={}))
                else:
                    score = evaluation(session, b.id)
                    session.add(EvaluationEvidenceRecord(evaluation_id=score.id, event_id=speech.id, trial_id=b.id))
            session.flush()
    assert count(connection, AnalysisSessionRecord) == 0
    assert count(connection, TrialSessionRecord) == 0

