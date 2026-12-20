"""Validate first, then atomically insert immutable seed versions and projections."""
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path
from typing import Literal

from pydantic import Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from contracts.models import (Contract, Id, Text, VersionRef, LegalSource, Crime,
    TeachingCase, TeacherGuide, RoleCard, TrialPackage, Rubric, Role)
from .models import (User, ContentVersion, ContentLink, SourceSpanRecord, MaterialRecord,
    CitationLink, AcceptanceRecord, ImportRun)


class SeedConflict(ValueError):
    pass


class SeedManifest(Contract):
    schema_version: Literal['0.1.0']
    created_on: str
    synthetic: Literal[True]
    review_status: Literal['pending_review']
    teacher_reviewer: str | None
    cases: list[Id] = Field(min_length=1)
    sources: list[Id] = Field(min_length=1)
    crimes: list[Id] = Field(min_length=1)
    publication_allowed: Literal[False]
    note: Text


class RubricPolicy(Contract):
    id: Id
    version: int = Field(ge=1)
    status: Literal['draft', 'pending_review']
    role_templates: dict[Literal['prosecutor','defender'], Id]
    score_formula: Text
    coverage_formula: Text
    no_observation: Text
    teacher_override: Text


class CaseVariant(Contract):
    case_id: Id
    base_version: int = Field(ge=1)
    variant_id: Id
    version: int = Field(default=1, ge=1)
    hypothetical: Literal[True]
    change: Text
    expected: Text


def digest(payload):
    return sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


@dataclass(frozen=True)
class Record:
    kind: str
    id: str
    version: int
    status: str
    scope: str
    role: str | None
    payload: dict

    @property
    def key(self):
        return self.kind, self.id, self.version


@dataclass
class Bundle:
    manifest: dict
    records: dict[tuple, Record] = field(default_factory=dict)
    links: set[tuple] = field(default_factory=set)
    spans: list[dict] = field(default_factory=list)
    materials: list[dict] = field(default_factory=list)
    citations: set[tuple] = field(default_factory=set)

    def add(self, kind, id, version, status, scope, role, payload):
        record = Record(kind, id, version, status, scope, role, payload)
        if record.key in self.records:
            raise SeedConflict('DUPLICATE_CONTENT_KEY')
        if status not in {'draft', 'pending_review'}:
            raise SeedConflict('SEED_CANNOT_PUBLISH')
        self.records[record.key] = record
        return record

    def link(self, parent, relation, kind, ref):
        self.links.add((*parent.key, relation, kind, ref.id, ref.version))


def load_bundle(root: Path) -> Bundle:
    manifest = SeedManifest.model_validate(read(root/'manifest.json'))
    for values in [manifest.cases,manifest.sources,manifest.crimes]:
        if len(values) != len(set(values)):
            raise SeedConflict('DUPLICATE_MANIFEST_ID')
    bundle = Bundle(manifest=manifest.model_dump(mode='json'))
    for id in manifest.sources:
        source = LegalSource.model_validate(read(root/'sources'/f'{id}.json'))
        if source.ref.id != id: raise SeedConflict('SOURCE_ID_MISMATCH')
        record = bundle.add('source',id,source.ref.version,source.review.status,'public',None,source.model_dump(mode='json'))
        for span in source.spans:
            bundle.spans.append(dict(id=span.id, source_kind='source',source_id=id,source_version=record.version,
                locator=span.locator,text=span.text,page=span.page))
    for id in manifest.crimes:
        crime = Crime.model_validate(read(root/'crimes'/f'{id}.json'))
        if crime.ref.id != id: raise SeedConflict('CRIME_ID_MISMATCH')
        record = bundle.add('crime',id,crime.ref.version,crime.review.status,'public',None,crime.model_dump(mode='json'))
        for ref in crime.source_refs:bundle.link(record,'source','source',ref)
    for role in ['prosecutor','defender']:
        rubric = Rubric.model_validate(read(root/'rubrics'/f'{role}.json'))
        if rubric.role != role: raise SeedConflict('RUBRIC_ROLE_MISMATCH')
        bundle.add('rubric',rubric.ref.id,rubric.ref.version,rubric.review.status,'teacher_private',None,rubric.model_dump(mode='json'))
    policy = RubricPolicy.model_validate(read(root/'rubrics/core.json'))
    if set(policy.role_templates) != {'prosecutor','defender'}:raise SeedConflict('RUBRIC_TEMPLATES_MISSING')
    policy_record = bundle.add('rubric_policy',policy.id,policy.version,policy.status,'teacher_private',None,policy.model_dump(mode='json'))
    for role, id in policy.role_templates.items():
        target=bundle.records.get(('rubric',id,policy.version))
        if not target or target.payload['role'] != role:raise SeedConflict('RUBRIC_TEMPLATE_MISMATCH')
        bundle.link(policy_record,'template','rubric',VersionRef(id=id,version=policy.version))
    for id in manifest.cases:
        folder=root/'cases'/id
        case=TeachingCase.model_validate(read(folder/'public.json'))
        if case.ref.id != id:raise SeedConflict('CASE_ID_MISMATCH')
        record=bundle.add('case',id,case.ref.version,case.review.status,'public',None,case.model_dump(mode='json'))
        for crime_id in case.crime_ids:
            bundle.link(record,'crime','crime',VersionRef(id=crime_id,version=1))
        for material in case.materials:
            bundle.materials.append(dict(owner_kind='case',owner_id=id,owner_version=case.ref.version,
                id=material.id,case_kind='case',case_id=id,case_version=case.ref.version,
                access_scope='public',owner_role=None,payload=material.model_dump(mode='json')))
        guide=TeacherGuide.model_validate(read(folder/'teacher_private.json'))
        if guide.case != case.ref:raise SeedConflict('GUIDE_CASE_MISMATCH')
        guide_record=bundle.add('teacher_guide',id+'.guide',case.ref.version,guide.review.status,'teacher_private',None,guide.model_dump(mode='json'))
        bundle.link(guide_record,'case','case',case.ref)
        for citation in guide.citations:bundle.citations.add((*guide_record.key,citation.span_id))
        for role in Role:
            card=RoleCard.model_validate(read(folder/'roles'/f'{role}.json'))
            if card.case != case.ref or card.role != role:raise SeedConflict('ROLE_CARD_MISMATCH')
            card_record=bundle.add('role_card',id+'.'+role,case.ref.version,'pending_review','role_private',role,card.model_dump(mode='json'))
            bundle.link(card_record,'case','case',case.ref)
            for material in card.private_materials:
                bundle.materials.append(dict(owner_kind='role_card',owner_id=card_record.id,owner_version=card_record.version,
                    id=material.id,case_kind='case',case_id=id,case_version=case.ref.version,
                    access_scope='role_private',owner_role=role,payload=material.model_dump(mode='json')))
        package=TrialPackage.model_validate(read(folder/'trial_package.json'))
        if package.case != case.ref:raise SeedConflict('PACKAGE_CASE_MISMATCH')
        if set(package.public_material_ids)-{m.id for m in case.materials}:raise SeedConflict('UNKNOWN_PACKAGE_MATERIAL')
        package_record=bundle.add('trial_package',package.ref.id,package.ref.version,package.review.status,'public',None,package.model_dump(mode='json'))
        bundle.link(package_record,'case','case',case.ref)
        for role, ref in package.role_card_refs.items():
            if ref.id != id+'.'+role:raise SeedConflict('PACKAGE_ROLE_MISMATCH')
            bundle.link(package_record,'role','role_card',ref)
        for ref in package.source_refs:bundle.link(package_record,'source','source',ref)
        bundle.link(package_record,'rubric','rubric_policy',package.rubric)
        if (folder/'variant.json').exists():
            variant=CaseVariant.model_validate(read(folder/'variant.json'))
            if variant.case_id!=id or variant.base_version!=case.ref.version:raise SeedConflict('VARIANT_CASE_MISMATCH')
            variant_record=bundle.add('case_variant',variant.variant_id,variant.version,'pending_review','teacher_private',None,variant.model_dump(mode='json'))
            bundle.link(variant_record,'case','case',case.ref)
    for link in bundle.links:
        if (link[4],link[5],link[6]) not in bundle.records:raise SeedConflict('DANGLING_CONTENT_REFERENCE')
    span_ids=[s['id'] for s in bundle.spans]
    if len(span_ids)!=len(set(span_ids)):raise SeedConflict('SPAN_ID_REUSED')
    if any(c[3] not in span_ids for c in bundle.citations):raise SeedConflict('UNKNOWN_CITATION_SPAN')
    return bundle


USERS = [
    dict(id='student-1',display_name='演示学生',role='student',active=True),
    dict(id='teacher-1',display_name='演示教师',role='teacher',active=True),
    dict(id='project_owner',display_name='项目负责人',role='project_owner',active=True),
]


def ensure_projection(session: Session, model, key, values):
    existing = session.get(model,key)
    if existing is None:
        session.add(model(**values))
    elif any(getattr(existing,name) != value for name,value in values.items()):
        raise SeedConflict('EXISTING_PROJECTION_CONFLICT')


def matches_seed(existing, record):
    canonical = dict(existing.payload)
    reviewed = existing.status == 'published' and record.status in ('draft', 'pending_review')
    if reviewed and 'review' in canonical:
        canonical['review'] = record.payload.get('review')
    return (existing.checksum == digest(existing.payload) and canonical == record.payload
            and (reviewed or existing.status == record.status)
            and existing.access_scope == record.scope and existing.owner_role == record.role)


def import_bundle(session: Session, bundle: Bundle, acceptance: dict | None = None):
    """Caller owns transaction. Any exception must roll back the entire call."""
    if not session.in_transaction():raise RuntimeError('IMPORT_REQUIRES_TRANSACTION')
    # Serialize importer writers for correctness, not for performance tuning.
    session.execute(text('SELECT pg_advisory_xact_lock(336471133260)'))
    for data in USERS:ensure_projection(session,User,data['id'],data)
    session.flush()
    inserted=unchanged=0
    for key,record in sorted(bundle.records.items()):
        existing=session.get(ContentVersion,key)
        if existing:
            if not matches_seed(existing, record):
                raise SeedConflict('CONTENT_VERSION_CONFLICT: '+record.kind+'/'+record.id)
            unchanged+=1
        else:
            session.add(ContentVersion(kind=record.kind,id=record.id,version=record.version,status=record.status,
                access_scope=record.scope,owner_role=record.role,payload=record.payload,checksum=digest(record.payload)))
            inserted+=1
    session.flush()
    for span in bundle.spans:ensure_projection(session,SourceSpanRecord,span['id'],span)
    session.flush()
    for values in bundle.materials:
        key=tuple(values[n] for n in ['owner_kind','owner_id','owner_version','id'])
        ensure_projection(session,MaterialRecord,key,values)
    for link in sorted(bundle.links):
        fields=['parent_kind','parent_id','parent_version','relation','child_kind','child_id','child_version']
        ensure_projection(session,ContentLink,link,dict(zip(fields,link)))
    for citation in sorted(bundle.citations):
        fields=['parent_kind','parent_id','parent_version','span_id']
        ensure_projection(session,CitationLink,citation,dict(zip(fields,citation)))
    if acceptance:
        if acceptance.get('reviewer_id')!='project_owner' or acceptance.get('decision')!='accepted_for_demo_iteration':
            raise SeedConflict('INVALID_OWNER_ACCEPTANCE')
        ensure_projection(session,AcceptanceRecord,'T004.owner.2026-12-09',dict(
            id='T004.owner.2026-12-09',reviewer_id='project_owner',task_id='T004',
            checksum=digest(acceptance),payload=acceptance))
    session.flush()
    session.add(ImportRun(manifest_checksum=digest(bundle.manifest),inserted=inserted,unchanged=unchanged))
    session.flush()
    return {'inserted':inserted,'unchanged':unchanged,'published':0,
        'spans':len(bundle.spans),'materials':len(bundle.materials),
        'content_links':len(bundle.links),'citation_links':len(bundle.citations)}
