"""All database tests migrate and clean up their own isolated schema."""
import re
import asyncio
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session
from sqlalchemy.engine import make_url
from pydantic import SecretStr
from fastapi.testclient import TestClient

from apps.api.app.settings import ROOT, Settings
from apps.api.app.main import create_app
from apps.api.app.storage.models import User
from apps.api.app.storage.seed import USERS


@pytest.fixture
def database():
    settings = Settings()
    if not settings.database_url:
        pytest.skip('PostgreSQL not configured; run npm run setup and npm run db:local')
    engine = create_engine(settings.database_url.get_secret_value(), hide_parameters=True)
    schema = 'test_demo_' + uuid4().hex
    assert re.fullmatch(r'test_demo_[0-9a-f]{32}', schema)
    try:
        with engine.connect() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            connection.commit()
            connection.execute(text(f'SET search_path TO "{schema}"'))
            connection.commit()
            config = Config(str(ROOT / 'alembic.ini'))
            config.set_main_option('script_location', str(ROOT / 'apps/api/migrations'))
            config.attributes.update(connection=connection, skip_logging=True)
            try:
                command.upgrade(config, 'head')
                connection.commit()
                yield connection, config
            finally:
                connection.rollback()
                connection.execute(text('SET search_path TO public'))
                assert re.fullmatch(r'test_demo_[0-9a-f]{32}', schema)
                connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
                connection.commit()
    finally:
        engine.dispose()


@pytest.fixture
def api_client(database):
    connection, _ = database
    schema = connection.scalar(text('SELECT current_schema()'))
    connection.commit()
    with Session(connection) as session, session.begin():
        session.add_all(User(**u) for u in USERS)
        session.add(User(id='student-2', display_name='第二学生', role='student'))
        session.flush()
        from apps.api.app.storage.models import login_sessions
        from apps.api.app.accounts import digest
        from datetime import datetime, timedelta, timezone
        for uid in session.scalars(select(User.id)):
            session.execute(login_sessions.insert().values(user_id=uid, digest=digest('fixture-'+uid),
                expires_at=datetime.now(timezone.utc)+timedelta(minutes=30)))
    settings = Settings()
    url = make_url(settings.database_url.get_secret_value()).update_query_dict({'options': f'-csearch_path={schema}'})
    settings = settings.model_copy(update={'database_url': SecretStr(url.render_as_string(hide_password=False)),
        'llm_api_key': None, 'app_environment': 'test', 'event_poll_seconds': 0.02, 'event_heartbeat_seconds': 0.1})
    app = create_app(settings)
    with TestClient(app, backend_options={'loop_factory': asyncio.SelectorEventLoop}) as client:
        yield client, connection, app, settings
