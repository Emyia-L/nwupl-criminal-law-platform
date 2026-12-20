from logging.config import fileConfig
from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool
from apps.api.app.settings import Settings
from apps.api.app.storage.models import Base

config = context.config
if config.config_file_name and not config.attributes.get('skip_logging'):
    fileConfig(config.config_file_name, disable_existing_loggers=False)
target_metadata = Base.metadata


def apply(connection):
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(url='postgresql+psycopg://', target_metadata=target_metadata,
        literal_binds=True, dialect_opts={'paramstyle': 'named'})
    with context.begin_transaction():
        context.run_migrations()
elif config.attributes.get('connection') is not None:
    apply(config.attributes['connection'])
else:
    settings = Settings()
    if not settings.database_url:
        raise RuntimeError('DATABASE_URL not configured; run npm run setup.')
    engine = create_engine(settings.database_url.get_secret_value(), poolclass=NullPool, echo=False, hide_parameters=True)
    try:
        with engine.connect() as connection:
            apply(connection)
    finally:
        engine.dispose()
