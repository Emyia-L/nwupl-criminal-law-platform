"""PostgreSQL persistence baseline. JSONB preserves validated domain documents."""
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (Table, Column, Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint,
    Integer, MetaData, String, Text, UniqueConstraint, Uuid, func)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        'pk': 'pk_%(table_name)s', 'uq': 'uq_%(table_name)s_%(column_0_N_name)s',
        'fk': 'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s',
        'ix': 'ix_%(table_name)s_%(column_0_name)s', 'ck': 'ck_%(table_name)s_%(constraint_name)s',
    })


ROLES = "'judge','prosecutor','defender','witness'"
STATUSES = "'created','running','waiting_input','paused','completed','failed','cancelled'"
KINDS = "'crime','knowledge_point','source','case','teacher_guide','role_card','trial_package','rubric','rubric_policy','case_variant'"


class User(Base):
    __tablename__ = 'demo_users'
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    auth_version: Mapped[int] = mapped_column(Integer, default=1, server_default='1')
    __table_args__ = (CheckConstraint("role IN ('student','teacher','project_owner')", name='role'),
        CheckConstraint('auth_version > 0', name='auth_version'))


class ResearchUpload(Base):
    __tablename__ = 'research_uploads'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey('demo_users.id'))
    request_key: Mapped[str] = mapped_column(String(128))
    filename: Mapped[str] = mapped_column(String(255))
    checksum: Mapped[str] = mapped_column(String(64))
    original: Mapped[bytes] = mapped_column(deferred=True)
    status: Mapped[str] = mapped_column(String(16))
    message: Mapped[str] = mapped_column(Text)
    spans: Mapped[list] = mapped_column(JSONB)
    __table_args__ = (UniqueConstraint('owner_id', 'request_key'),
        CheckConstraint("status IN ('parsed','unsupported','failed')", name='status'))


class ContentVersion(Base):
    __tablename__ = 'content_versions'
    kind: Mapped[str] = mapped_column(String(30), primary_key=True)
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(30))
    access_scope: Mapped[str] = mapped_column(String(30))
    owner_role: Mapped[str | None] = mapped_column(String(20))
    payload: Mapped[dict] = mapped_column(JSONB)
    checksum: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        CheckConstraint(f'kind IN ({KINDS})', name='kind'),
        CheckConstraint('version > 0', name='version'),
        CheckConstraint("status IN ('draft','pending_review','published','archived')", name='status'),
        CheckConstraint(f"(access_scope = 'role_private' AND owner_role IS NOT NULL AND owner_role IN ({ROLES})) OR (access_scope IN ('public','teacher_private') AND owner_role IS NULL)", name='audience'),
        CheckConstraint("(kind = 'role_card' AND access_scope = 'role_private') OR (kind IN ('teacher_guide','rubric','rubric_policy','case_variant') AND access_scope = 'teacher_private') OR (kind IN ('crime','knowledge_point','source','case','trial_package') AND access_scope = 'public')", name='kind_scope'),
    )


def content_fk(prefix):
    return ForeignKeyConstraint([prefix+'_kind', prefix+'_id', prefix+'_version'],
        ['content_versions.kind', 'content_versions.id', 'content_versions.version'])


class ContentLink(Base):
    __tablename__ = 'content_links'
    parent_kind: Mapped[str] = mapped_column(String(30), primary_key=True)
    parent_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    parent_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    relation: Mapped[str] = mapped_column(String(40), primary_key=True)
    child_kind: Mapped[str] = mapped_column(String(30), primary_key=True)
    child_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    child_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    __table_args__ = (content_fk('parent'), content_fk('child'))


class SourceSpanRecord(Base):
    __tablename__ = 'source_spans'
    # Global, immutable span ID: new source versions must allocate new span IDs.
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    source_kind: Mapped[str] = mapped_column(String(30), default='source')
    source_id: Mapped[str] = mapped_column(String(100))
    source_version: Mapped[int] = mapped_column(Integer)
    locator: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer)
    __table_args__ = (content_fk('source'), CheckConstraint("source_kind='source'", name='kind'),
        CheckConstraint('page IS NULL OR page > 0', name='page'))


class MaterialRecord(Base):
    __tablename__ = 'materials'
    owner_kind: Mapped[str] = mapped_column(String(30), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    owner_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    case_kind: Mapped[str] = mapped_column(String(30), default='case')
    case_id: Mapped[str] = mapped_column(String(100))
    case_version: Mapped[int] = mapped_column(Integer)
    access_scope: Mapped[str] = mapped_column(String(30))
    owner_role: Mapped[str | None] = mapped_column(String(20))
    payload: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (content_fk('owner'), content_fk('case'),
        CheckConstraint("case_kind='case'", name='case_kind'),
        CheckConstraint(f"(owner_kind='case' AND access_scope='public' AND owner_role IS NULL) OR (owner_kind='role_card' AND access_scope='role_private' AND owner_role IS NOT NULL AND owner_role IN ({ROLES}))", name='audience'))


class CitationLink(Base):
    __tablename__ = 'citation_links'
    parent_kind: Mapped[str] = mapped_column(String(30), primary_key=True)
    parent_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    parent_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    span_id: Mapped[str] = mapped_column(String(100), ForeignKey('source_spans.id'), primary_key=True)
    __table_args__ = (content_fk('parent'),)


class AcceptanceRecord(Base):
    __tablename__ = 'content_acceptances'
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    reviewer_id: Mapped[str] = mapped_column(String(100), ForeignKey('demo_users.id'))
    task_id: Mapped[str] = mapped_column(String(30))
    checksum: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSONB)


class AnalysisSessionRecord(Base):
    __tablename__ = 'analysis_sessions'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[str] = mapped_column(String(100), ForeignKey('demo_users.id'))
    case_kind: Mapped[str] = mapped_column(String(30), default='case')
    case_id: Mapped[str | None] = mapped_column(String(100))
    case_version: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default='created')
    revision: Mapped[int] = mapped_column(Integer, default=0)
    generation: Mapped[int] = mapped_column(Integer, default=0)
    manifest: Mapped[dict] = mapped_column(JSONB)
    pending_question_ids: Mapped[list] = mapped_column(JSONB, default=list)
    checkpoint_id: Mapped[str | None] = mapped_column(String(100))
    __table_args__ = (content_fk('case'), CheckConstraint("case_kind='case'", name='case_kind'),
        CheckConstraint('(case_id IS NULL) = (case_version IS NULL)', name='case_pair'),
        CheckConstraint(f'status IN ({STATUSES})', name='status'),
        CheckConstraint('revision >= 0 AND generation >= 0', name='counters'))


class AnalysisRevisionRecord(Base):
    __tablename__ = 'analysis_revisions'
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey('analysis_sessions.id'))
    parent_id: Mapped[str | None] = mapped_column(String(100))
    parent_version: Mapped[int | None] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (UniqueConstraint('session_id', 'id', 'version'),
        ForeignKeyConstraint(['session_id','parent_id','parent_version'], ['analysis_revisions.session_id','analysis_revisions.id','analysis_revisions.version']),
        CheckConstraint('version > 0', name='version'),
        CheckConstraint('(parent_id IS NULL) = (parent_version IS NULL)', name='parent_pair'))


class CourtPackRecord(Base):
    __tablename__='court_packs'
    id: Mapped[str]=mapped_column(String(100),primary_key=True)
    owner_id: Mapped[str]=mapped_column(String(100),ForeignKey('demo_users.id'))
    key: Mapped[str]=mapped_column(String(128))
    digest: Mapped[str]=mapped_column(String(64))
    payload: Mapped[dict]=mapped_column(JSONB)
    __table_args__=(UniqueConstraint('owner_id','key'),)


class TrialSessionRecord(Base):
    __tablename__ = 'trial_sessions'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[str] = mapped_column(String(100), ForeignKey('demo_users.id'))
    package_kind: Mapped[str] = mapped_column(String(30), default='trial_package')
    package_id: Mapped[str] = mapped_column(String(100))
    package_version: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(30))
    student_role: Mapped[str | None] = mapped_column(String(20))
    speaker: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30), default='created')
    stage: Mapped[str] = mapped_column(String(30), default='preparation')
    revision: Mapped[int] = mapped_column(Integer, default=0)
    generation: Mapped[int] = mapped_column(Integer, default=0)
    manifest: Mapped[dict] = mapped_column(JSONB)
    parent_trial_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey('trial_sessions.id'))
    __table_args__ = (content_fk('package'),
        CheckConstraint("package_kind='trial_package'", name='package_kind'),
        CheckConstraint(f'status IN ({STATUSES})', name='status'),
        CheckConstraint("stage IN ('preparation','opening','investigation','debate','closing','finished')", name='stage'),
        CheckConstraint(f'speaker IS NULL OR speaker IN ({ROLES})', name='speaker'),
        CheckConstraint("(mode='observe' AND student_role IS NULL) OR (mode='student_prosecutor' AND student_role IS NOT NULL AND student_role='prosecutor') OR (mode='student_defender' AND student_role IS NOT NULL AND student_role='defender')", name='student_role'),
        CheckConstraint("status != 'waiting_input' OR (student_role IS NOT NULL AND speaker IS NOT NULL AND student_role=speaker)", name='waiting'),
        CheckConstraint("status != 'completed' OR (stage='finished' AND speaker IS NULL)", name='completed'),
        CheckConstraint('revision >= 0 AND generation >= 0', name='counters'))


class TrialEventRecord(Base):
    __tablename__ = 'trial_events'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey('trial_sessions.id'))
    sequence: Mapped[int] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer)
    generation: Mapped[int] = mapped_column(Integer)
    access_scope: Mapped[str] = mapped_column(String(30))
    owner_role: Mapped[str | None] = mapped_column(String(20))
    actor_user_id: Mapped[str | None] = mapped_column(String(100), ForeignKey('demo_users.id'))
    payload: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint('session_id','sequence'), UniqueConstraint('session_id','id'),
        CheckConstraint('sequence > 0 AND revision >= 0 AND generation >= 0', name='counters'),
        CheckConstraint(f"(access_scope='role_private' AND owner_role IS NOT NULL AND owner_role IN ({ROLES})) OR (access_scope IN ('public','teacher_private') AND owner_role IS NULL)", name='audience'))


class TrialCheckpointRecord(Base):
    __tablename__ = 'trial_checkpoints'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey('trial_sessions.id'))
    last_event_id: Mapped[UUID | None] = mapped_column(Uuid)
    controller_state: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (ForeignKeyConstraint(['session_id','last_event_id'],['trial_events.session_id','trial_events.id']),)


class RoleSnapshotRecord(Base):
    __tablename__ = 'role_snapshots'
    checkpoint_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey('trial_checkpoints.id'), primary_key=True)
    role: Mapped[str] = mapped_column(String(20), primary_key=True)
    agent_state: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (CheckConstraint(f'role IN ({ROLES})', name='role'),)


class DeliveryReceipt(Base):
    __tablename__='delivery_receipts'
    id:Mapped[UUID]=mapped_column(Uuid,primary_key=True,default=uuid4)
    owner_id:Mapped[str]=mapped_column(String(100),ForeignKey('demo_users.id'))
    operation:Mapped[str]=mapped_column(String(120))
    key:Mapped[str]=mapped_column(String(128))
    digest:Mapped[str]=mapped_column(String(64))
    payload:Mapped[dict]=mapped_column(JSONB)
    __table_args__=(UniqueConstraint('owner_id','operation','key'),)


class EvaluationRecord(Base):
    __tablename__ = 'evaluations'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    trial_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey('trial_sessions.id'))
    rubric_kind: Mapped[str] = mapped_column(String(30), default='rubric')
    rubric_id: Mapped[str] = mapped_column(String(100))
    rubric_version: Mapped[int] = mapped_column(Integer)
    reviewer_id: Mapped[str | None] = mapped_column(String(100), ForeignKey('demo_users.id'))
    supersedes: Mapped[UUID | None] = mapped_column(Uuid)
    payload: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (content_fk('rubric'), CheckConstraint("rubric_kind='rubric'", name='rubric_kind'),
        UniqueConstraint('trial_id','id'),
        ForeignKeyConstraint(['trial_id','supersedes'],['evaluations.trial_id','evaluations.id']))


class EvaluationEvidenceRecord(Base):
    __tablename__ = 'evaluation_evidence'
    evaluation_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    event_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    trial_id: Mapped[UUID] = mapped_column(Uuid)
    __table_args__ = (
        ForeignKeyConstraint(['trial_id','evaluation_id'],['evaluations.trial_id','evaluations.id']),
        ForeignKeyConstraint(['trial_id','event_id'],['trial_events.session_id','trial_events.id']))


class LearningRecordRow(Base):
    __tablename__ = 'learning_records'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[str] = mapped_column(String(100), ForeignKey('demo_users.id'))
    activity: Mapped[str] = mapped_column(String(30))
    target_kind: Mapped[str | None] = mapped_column(String(30))
    target_id: Mapped[str] = mapped_column(String(100))
    target_version: Mapped[int] = mapped_column(Integer)
    analysis_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey('analysis_sessions.id'))
    trial_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey('trial_sessions.id'))
    payload: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (content_fk('target'),
        CheckConstraint("target_kind IS NOT NULL OR (analysis_id IS NOT NULL AND activity='analysis' AND target_id=CAST(analysis_id AS varchar) AND target_version=1)",name='personal_analysis'),
        CheckConstraint("activity IN ('study','exercise','analysis','trial','review')", name='activity'),
        CheckConstraint('analysis_id IS NULL OR trial_id IS NULL', name='session_kind'))


class CourseEdition(Base):
    __tablename__ = 'course_editions'
    version: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    checksum: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSONB)
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey('demo_users.id'))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint('version > 0', name='version'),
        CheckConstraint('(reviewer_id IS NULL) = (reviewed_at IS NULL)', name='review'))


class ImportRun(Base):
    __tablename__ = 'import_runs'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    manifest_checksum: Mapped[str] = mapped_column(String(64))
    inserted: Mapped[int] = mapped_column(Integer)
    unchanged: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RuntimeSpan(Base):
    __tablename__ = 'runtime_spans'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    call_id: Mapped[UUID] = mapped_column(Uuid)
    trace_id: Mapped[UUID] = mapped_column(Uuid)
    request_id: Mapped[UUID] = mapped_column(Uuid)
    parent_id: Mapped[UUID | None] = mapped_column(Uuid)
    session_id: Mapped[UUID | None] = mapped_column(Uuid)
    owner_id: Mapped[str | None] = mapped_column(String(100), ForeignKey('demo_users.id'))
    role: Mapped[str | None] = mapped_column(String(20))
    engine: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(20))
    operation: Mapped[str] = mapped_column(String(100))
    model: Mapped[str | None] = mapped_column(String(120))
    attempt: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))
    input_versions: Mapped[list] = mapped_column(JSONB)
    input_digest: Mapped[str] = mapped_column(String(64))
    input_bytes: Mapped[int] = mapped_column(Integer)
    output_digest: Mapped[str | None] = mapped_column(String(64))
    output_bytes: Mapped[int | None] = mapped_column(Integer)
    usage: Mapped[dict] = mapped_column(JSONB, default=dict)
    error_code: Mapped[str | None] = mapped_column(String(40))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    __table_args__ = (
        UniqueConstraint('trace_id', 'id'),
        ForeignKeyConstraint(['trace_id', 'parent_id'], ['runtime_spans.trace_id', 'runtime_spans.id']),
        CheckConstraint("engine IN ('langgraph','agentscope','shared')", name='engine'),
        CheckConstraint("kind IN ('model','tool','workflow')", name='kind'),
        CheckConstraint("status IN ('running','succeeded','failed','cancelled')", name='status'),
        CheckConstraint(f'role IS NULL OR role IN ({ROLES})', name='role'),
        CheckConstraint('attempt > 0 AND input_bytes >= 0', name='input'),
        CheckConstraint("(status='running' AND finished_at IS NULL AND duration_ms IS NULL) OR (status!='running' AND finished_at IS NOT NULL AND duration_ms >= 0)", name='completion'),
    )


class InteractionSession(Base):
    __tablename__ = 'interaction_sessions'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[str] = mapped_column(String(100), ForeignKey('demo_users.id'))
    kind: Mapped[str] = mapped_column(String(30))
    label: Mapped[str] = mapped_column(String(200))
    analysis_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey('analysis_sessions.id'))
    trial_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey('trial_sessions.id'))
    student_role: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30), default='created')
    revision: Mapped[int] = mapped_column(Integer, default=0)
    generation: Mapped[int] = mapped_column(Integer, default=0)
    access_version: Mapped[int] = mapped_column(Integer, default=1)
    next_sequence: Mapped[int] = mapped_column(Integer, default=1)
    pending_questions: Mapped[list] = mapped_column(JSONB, default=list)
    state: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        CheckConstraint("(kind='transport_probe' AND analysis_id IS NULL AND trial_id IS NULL AND student_role IS NULL) OR (kind='analysis' AND analysis_id IS NOT NULL AND analysis_id=id AND trial_id IS NULL AND student_role IS NULL) OR (kind='trial' AND trial_id IS NOT NULL AND trial_id=id AND analysis_id IS NULL)", name='binding'),
        CheckConstraint(f'status IN ({STATUSES})', name='status'),
        CheckConstraint(f'student_role IS NULL OR student_role IN ({ROLES})', name='role'),
        CheckConstraint('revision >= 0 AND generation >= 0 AND access_version > 0 AND next_sequence > 0', name='counters'),
        CheckConstraint("status != 'waiting_input' OR jsonb_array_length(pending_questions) > 0", name='waiting'),
    )


class InteractionEvent(Base):
    __tablename__ = 'interaction_events'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey('interaction_sessions.id'))
    sequence: Mapped[int] = mapped_column(Integer)
    access_scope: Mapped[str] = mapped_column(String(30))
    owner_role: Mapped[str | None] = mapped_column(String(20))
    payload: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint('session_id', 'sequence'),
        CheckConstraint('sequence > 0', name='sequence'),
        CheckConstraint(f"(access_scope='role_private' AND owner_role IS NOT NULL AND owner_role IN ({ROLES})) OR (access_scope IN ('public','teacher_private') AND owner_role IS NULL)", name='audience'))


class InteractionCommand(Base):
    __tablename__ = 'interaction_commands'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[str] = mapped_column(String(100), ForeignKey('demo_users.id'))
    operation: Mapped[str] = mapped_column(String(160))
    key: Mapped[str] = mapped_column(String(128))
    request_digest: Mapped[str] = mapped_column(String(64))
    request_payload: Mapped[dict] = mapped_column(JSONB)
    session_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey('interaction_sessions.id'))
    response_payload: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint('user_id', 'operation', 'key'),)


class EventCursor(Base):
    __tablename__ = 'event_cursors'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey('interaction_sessions.id'))
    user_id: Mapped[str] = mapped_column(String(100), ForeignKey('demo_users.id'))
    user_role: Mapped[str] = mapped_column(String(20))
    auth_version: Mapped[int] = mapped_column(Integer, default=1, server_default='1')
    access_version: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint('position >= 0 AND access_version > 0', name='position'),
        CheckConstraint('auth_version > 0', name='auth_version'))

from .class_schema import classroom_tables

credentials, login_sessions, classrooms, members, assignments, submissions = classroom_tables(Base.metadata)

account_recovery = Table(
    "account_recovery", Base.metadata,
    Column("user_id", String(100), ForeignKey("demo_users.id"), primary_key=True),
    Column("digest", String(64), nullable=False),
)
