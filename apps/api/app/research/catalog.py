"""Build the searchable corpus from visible, typed content versions."""
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256

from sqlalchemy import select
from contracts.models import Crime, LegalSource, SourceSpan, TeachingCase
from contracts.research import CatalogEntry
from ..access.service import AccessService
from ..storage.models import ContentVersion


@dataclass
class Document:
    entry: CatalogEntry
    spans: list[SourceSpan]


def indexed_source(source, names=()):
    entry = CatalogEntry(ref=source.ref, title=source.title,
        category='official_case' if source.kind == 'case' else source.kind,
        provenance=str(source.url) if source.url else None, filename=source.filename or f'{source.ref.id}.json', review=source.review,
        effective_until=source.effective_until, jurisdiction=source.jurisdiction,
        published_on=source.published_on, effective_on=source.effective_on, verified_on=source.verified_on,
        verification=source.verification, note=source.consolidation_note, crime_names=sorted(set(names)))
    return Document(entry, source.spans)


def indexed_case(case, names):
    category, origin = {
        'synthetic': ('synthetic_case', '项目合成教学案例'),
        'official_case': ('official_case', '案例库登记的公开案例，原始出处须核对'),
        'user_supplied': ('user_material', '用户提供的案例'),
    }[case.origin]
    entry = CatalogEntry(ref=case.ref, title=case.title, category=category, provenance=origin,
        filename=f'{case.ref.id}/public.json', review=case.review, verification='teaching_material',
        note='案例材料用于事实核对与讨论。', crime_names=sorted(names))
    spans = []
    for material in case.materials:
        key = f'{case.ref.id}:{case.ref.version}:{material.id}'.encode()
        spans.append(SourceSpan(id='case.' + sha256(key).hexdigest(), source=case.ref,
                               locator=material.title, text=material.text))
    return Document(entry, spans)


def visible_rows(user):
    query = select(ContentVersion).where(ContentVersion.kind.in_(['source', 'case', 'crime']),
                                        ContentVersion.access_scope == 'public')
    if not user.teacher:
        query = query.where(ContentVersion.status == 'published')
    return query.order_by(ContentVersion.kind, ContentVersion.id, ContentVersion.version.desc())


async def library(session, user):
    rows = (await session.scalars(visible_rows(user))).all()
    crime_names, source_names = defaultdict(set), defaultdict(set)
    for row in rows:
        if row.kind == 'crime':
            crime = AccessService._consistent(row, Crime)
            crime_names[row.id].add(crime.name)
            for ref in crime.source_refs:
                source_names[ref.id, ref.version].add(crime.name)
    documents = []
    for row in rows:
        if row.kind == 'source':
            source = AccessService._consistent(row, LegalSource)
            documents.append(indexed_source(source, source_names[row.id, row.version]))
        elif row.kind == 'case':
            case = AccessService._consistent(row, TeachingCase)
            names = {name for key in case.crime_ids for name in crime_names[key]}
            documents.append(indexed_case(case, names))
    return documents
