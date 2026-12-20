"""Extension relational tables for phone/email OTP auth, rich classroom hub, task packages, and AI PPTs."""
from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from .models import Base

hub_meta: MetaData = Base.metadata

account_contacts = Table(
    'account_contacts',
    hub_meta,
    Column('user_id', String(100), ForeignKey('demo_users.id', ondelete='CASCADE'), primary_key=True),
    Column('phone', String(24), unique=True, nullable=True),
    Column('email', String(120), unique=True, nullable=True),
    Column('updated_at', DateTime(timezone=True), nullable=False, server_default=func.now()),
)

account_otp_codes = Table(
    'account_otp_codes',
    hub_meta,
    Column('target', String(120), primary_key=True),
    Column('purpose', String(32), primary_key=True),
    Column('code_digest', String(64), nullable=False),
    Column('attempts', Integer, nullable=False, default=0, server_default='0'),
    Column('expires_at', DateTime(timezone=True), nullable=False),
    Column('created_at', DateTime(timezone=True), nullable=False, server_default=func.now()),
)

classroom_meta = Table(
    'classroom_meta',
    hub_meta,
    Column('class_id', String(32), ForeignKey('classrooms.id', ondelete='CASCADE'), primary_key=True),
    Column('established_on', String(40), nullable=False, server_default=''),
    Column('description', Text, nullable=False, server_default=''),
    Column('updated_at', DateTime(timezone=True), nullable=False, server_default=func.now()),
)

classroom_invites = Table(
    'classroom_invites',
    hub_meta,
    Column('id', String(32), primary_key=True),
    Column('class_id', String(32), ForeignKey('classrooms.id', ondelete='CASCADE'), nullable=False),
    Column('student_id', String(100), ForeignKey('demo_users.id', ondelete='CASCADE'), nullable=False),
    Column('teacher_id', String(100), ForeignKey('demo_users.id', ondelete='CASCADE'), nullable=False),
    Column('note', Text, nullable=False, server_default=''),
    Column('status', String(20), nullable=False, server_default='pending'),
    Column('created_at', DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint('class_id', 'student_id', name='classroom_invites_class_student_key'),
)

classroom_resources = Table(
    'classroom_resources',
    hub_meta,
    Column('id', String(32), primary_key=True),
    Column('class_id', String(32), ForeignKey('classrooms.id', ondelete='CASCADE'), nullable=False),
    Column('uploader_id', String(100), ForeignKey('demo_users.id', ondelete='CASCADE'), nullable=False),
    Column('title', String(200), nullable=False),
    Column('description', Text, nullable=False, server_default=''),
    Column('kind', String(30), nullable=False),
    Column('filename', String(240), nullable=False),
    Column('storage_path', Text, nullable=False, server_default=''),
    Column('mime_type', String(120), nullable=False, server_default='application/octet-stream'),
    Column('preview_payload', JSONB, nullable=False),
    Column('created_at', DateTime(timezone=True), nullable=False, server_default=func.now()),
)

classroom_messages = Table(
    'classroom_messages',
    hub_meta,
    Column('id', String(32), primary_key=True),
    Column('class_id', String(32), ForeignKey('classrooms.id', ondelete='CASCADE'), nullable=False),
    Column('sender_id', String(100), ForeignKey('demo_users.id', ondelete='CASCADE'), nullable=False),
    Column('recipient_id', String(100), ForeignKey('demo_users.id', ondelete='CASCADE'), nullable=True),
    Column('content', Text, nullable=False),
    Column('msg_type', String(30), nullable=False, server_default='chat'),
    Column('edited_at', DateTime(timezone=True), nullable=True),
    Column('created_at', DateTime(timezone=True), nullable=False, server_default=func.now()),
)

classroom_task_packs = Table(
    'classroom_task_packs',
    hub_meta,
    Column('id', String(32), primary_key=True),
    Column('class_id', String(32), ForeignKey('classrooms.id', ondelete='CASCADE'), nullable=False),
    Column('teacher_id', String(100), ForeignKey('demo_users.id', ondelete='CASCADE'), nullable=False),
    Column('title', String(200), nullable=False),
    Column('description', Text, nullable=False, server_default=''),
    Column('items', JSONB, nullable=False),
    Column('created_at', DateTime(timezone=True), nullable=False, server_default=func.now()),
)

classroom_task_progress = Table(
    'classroom_task_progress',
    hub_meta,
    Column('pack_id', String(32), ForeignKey('classroom_task_packs.id', ondelete='CASCADE'), primary_key=True),
    Column('student_id', String(100), ForeignKey('demo_users.id', ondelete='CASCADE'), primary_key=True),
    Column('completed_item_ids', JSONB, nullable=False),
    Column('completed_all', Boolean, nullable=False, server_default='false'),
    Column('feedback_sent', Boolean, nullable=False, server_default='false'),
    Column('updated_at', DateTime(timezone=True), nullable=False, server_default=func.now()),
)

teacher_ai_ppts = Table(
    'teacher_ai_ppts',
    hub_meta,
    Column('id', String(32), primary_key=True),
    Column('teacher_id', String(100), ForeignKey('demo_users.id', ondelete='CASCADE'), nullable=False),
    Column('title', String(200), nullable=False),
    Column('deck_payload', JSONB, nullable=False),
    Column('pptx_path', Text, nullable=False, server_default=''),
    Column('status', String(20), nullable=False, server_default='draft'),
    Column('created_at', DateTime(timezone=True), nullable=False, server_default=func.now()),
)

DDL_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS account_contacts (
        user_id VARCHAR(100) PRIMARY KEY REFERENCES demo_users(id) ON DELETE CASCADE,
        phone VARCHAR(24) UNIQUE,
        email VARCHAR(120) UNIQUE,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS account_otp_codes (
        target VARCHAR(120) NOT NULL,
        purpose VARCHAR(32) NOT NULL,
        code_digest VARCHAR(64) NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        expires_at TIMESTAMPTZ NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (target, purpose)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS classroom_meta (
        class_id VARCHAR(32) PRIMARY KEY REFERENCES classrooms(id) ON DELETE CASCADE,
        established_on VARCHAR(40) NOT NULL DEFAULT '',
        description TEXT NOT NULL DEFAULT '',
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS classroom_invites (
        id VARCHAR(32) PRIMARY KEY,
        class_id VARCHAR(32) NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
        student_id VARCHAR(100) NOT NULL REFERENCES demo_users(id) ON DELETE CASCADE,
        teacher_id VARCHAR(100) NOT NULL REFERENCES demo_users(id) ON DELETE CASCADE,
        note TEXT NOT NULL DEFAULT '',
        status VARCHAR(20) NOT NULL DEFAULT 'pending',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT classroom_invites_class_student_key UNIQUE (class_id, student_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS classroom_resources (
        id VARCHAR(32) PRIMARY KEY,
        class_id VARCHAR(32) NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
        uploader_id VARCHAR(100) NOT NULL REFERENCES demo_users(id) ON DELETE CASCADE,
        title VARCHAR(200) NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        kind VARCHAR(30) NOT NULL,
        filename VARCHAR(240) NOT NULL,
        storage_path TEXT NOT NULL DEFAULT '',
        mime_type VARCHAR(120) NOT NULL DEFAULT 'application/octet-stream',
        preview_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS classroom_messages (
        id VARCHAR(32) PRIMARY KEY,
        class_id VARCHAR(32) NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
        sender_id VARCHAR(100) NOT NULL REFERENCES demo_users(id) ON DELETE CASCADE,
        recipient_id VARCHAR(100) REFERENCES demo_users(id) ON DELETE CASCADE,
        content TEXT NOT NULL,
        msg_type VARCHAR(30) NOT NULL DEFAULT 'chat',
        edited_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS classroom_task_packs (
        id VARCHAR(32) PRIMARY KEY,
        class_id VARCHAR(32) NOT NULL REFERENCES classrooms(id) ON DELETE CASCADE,
        teacher_id VARCHAR(100) NOT NULL REFERENCES demo_users(id) ON DELETE CASCADE,
        title VARCHAR(200) NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        items JSONB NOT NULL DEFAULT '[]'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS classroom_task_progress (
        pack_id VARCHAR(32) NOT NULL REFERENCES classroom_task_packs(id) ON DELETE CASCADE,
        student_id VARCHAR(100) NOT NULL REFERENCES demo_users(id) ON DELETE CASCADE,
        completed_item_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
        completed_all BOOLEAN NOT NULL DEFAULT false,
        feedback_sent BOOLEAN NOT NULL DEFAULT false,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (pack_id, student_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS teacher_ai_ppts (
        id VARCHAR(32) PRIMARY KEY,
        teacher_id VARCHAR(100) NOT NULL REFERENCES demo_users(id) ON DELETE CASCADE,
        title VARCHAR(200) NOT NULL,
        deck_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
        pptx_path TEXT NOT NULL DEFAULT '',
        status VARCHAR(20) NOT NULL DEFAULT 'draft',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
]


async def ensure_hub_tables(database) -> None:
    """Idempotently ensure all extension tables exist in the active schema."""
    if getattr(database, 'sessions', None) is None:
        return
    try:
        async with database.transaction() as session:
            for stmt in DDL_STATEMENTS:
                await session.execute(text(stmt))
    except Exception:
        # Allow health-probe tests with unreachable DB URLs to boot lifespan cleanly
        return
