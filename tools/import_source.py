"""Register an immutable draft source version with its exact, globally unique span IDs."""
import argparse
from pathlib import Path
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from contracts.models import LegalSource
from apps.api.app.settings import Settings
from apps.api.app.storage.models import ContentVersion, SourceSpanRecord
from apps.api.app.storage.seed import SeedConflict, digest, ensure_projection


def register(session, source):
    if source.review.status not in ('draft','pending_review'):
        raise SeedConflict('IMPORT_REQUIRES_DRAFT_OR_PENDING_REVIEW')
    session.execute(text('SELECT pg_advisory_xact_lock(336471133260)'))
    payload = source.model_dump(mode='json')
    key = ('source', source.ref.id, source.ref.version)
    existing = session.get(ContentVersion, key)
    ensure_projection(session, ContentVersion, key, dict(kind='source', id=source.ref.id,
        version=source.ref.version, status=source.review.status, access_scope='public', owner_role=None,
        checksum=digest(payload), payload=payload))
    session.flush()
    for span in source.spans:
        ensure_projection(session, SourceSpanRecord, span.id, dict(id=span.id, source_kind='source',
            source_id=source.ref.id, source_version=source.ref.version, locator=span.locator,
            text=span.text, page=span.page))
    return 'unchanged' if existing else 'inserted'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    args = parser.parse_args()
    source = LegalSource.model_validate_json(args.source.read_bytes())
    engine = create_engine(Settings().database_url.get_secret_value(), hide_parameters=True)
    try:
        with Session(engine) as session, session.begin():
            result = register(session, source)
        print(source.ref.id, source.ref.version, result)
    finally:
        engine.dispose()
