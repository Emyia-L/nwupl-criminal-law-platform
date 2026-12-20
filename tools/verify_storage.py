"""Read-only storage acceptance report; no content payloads or connection secrets."""
import json
from datetime import datetime, timezone
from alembic.config import Config
from alembic.script import ScriptDirectory

from sqlalchemy import create_engine, func, inspect, select, text
from apps.api.app.settings import ROOT, Settings
from apps.api.app.storage.models import Base, ContentVersion, SourceSpanRecord, MaterialRecord, ContentLink, CitationLink
from apps.api.app.storage.seed import load_bundle, matches_seed


def run():
    settings = Settings()
    if not settings.database_url:
        raise RuntimeError('DATABASE_NOT_CONFIGURED')
    bundle = load_bundle(ROOT / 'content/seed')
    head = ScriptDirectory.from_config(Config(str(ROOT / 'alembic.ini'))).get_current_head()
    engine = create_engine(settings.database_url.get_secret_value(), hide_parameters=True)
    try:
        with engine.connect() as connection, connection.begin():
            connection.execute(text('SET TRANSACTION READ ONLY'))
            tables = set(inspect(connection).get_table_names())
            revision = connection.scalar(text('SELECT version_num FROM alembic_version'))
            counts = {name: connection.scalar(select(func.count()).select_from(table))
                for name, table in Base.metadata.tables.items()}
            statuses = dict(connection.execute(select(ContentVersion.status, func.count()).group_by(ContentVersion.status)).all())
            kinds = dict(connection.execute(select(ContentVersion.kind, func.count()).group_by(ContentVersion.kind)).all())
            checks = {
                'migration_at_head': revision == head,
                'all_business_tables_present': set(Base.metadata.tables) <= tables,
                'all_seed_versions_present': all(
                    (row := connection.execute(select(ContentVersion.__table__).where(
                        ContentVersion.kind == record.kind, ContentVersion.id == record.id,
                        ContentVersion.version == record.version)).first()) is not None and matches_seed(row, record)
                    for record in bundle.records.values()),
                'seed_projections_present': counts[SourceSpanRecord.__tablename__] >= len(bundle.spans)
                    and counts[MaterialRecord.__tablename__] >= len(bundle.materials)
                    and counts[ContentLink.__tablename__] >= len(bundle.links)
                    and counts[CitationLink.__tablename__] >= len(bundle.citations),
            }
    finally:
        engine.dispose()
    report = dict(checked_at=datetime.now(timezone.utc).isoformat(), task='storage_current', revision=revision,
        status='passed' if all(checks.values()) else 'failed', checks=checks, row_counts=counts,
        content_statuses=statuses, content_kinds=kinds,
        scope='Read-only storage validation; historical task reports are preserved.')
    target = ROOT / 'docs/validation/storage-current.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return all(checks.values())


if __name__ == '__main__':
    raise SystemExit(0 if run() else 1)
