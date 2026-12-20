"""Dated teacher release of immutable course snapshots."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('course_editions',
        sa.Column('version',sa.Integer(),primary_key=True,autoincrement=False),
        sa.Column('checksum',sa.String(64),nullable=False),
        sa.Column('payload',JSONB(),nullable=False),
        sa.Column('reviewer_id',sa.String(100),sa.ForeignKey('demo_users.id')),
        sa.Column('reviewed_at',sa.DateTime(timezone=True)),
        sa.CheckConstraint('version > 0',name='version'),
        sa.CheckConstraint('(reviewer_id IS NULL) = (reviewed_at IS NULL)',name='review'))


def downgrade():
    op.drop_table('course_editions')
