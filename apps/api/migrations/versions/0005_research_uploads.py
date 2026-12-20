"""Preserve original user materials and their immutable located passages."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('research_uploads',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('owner_id', sa.String(100), sa.ForeignKey('demo_users.id'), nullable=False),
        sa.Column('request_key', sa.String(128), nullable=False),
        sa.Column('filename', sa.String(255), nullable=False),
        sa.Column('checksum', sa.String(64), nullable=False),
        sa.Column('original', sa.LargeBinary(), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('spans', JSONB(), nullable=False),
        sa.UniqueConstraint('owner_id', 'request_key'),
        sa.CheckConstraint("status IN ('parsed','unsupported','failed')", name='status'))


def downgrade():
    op.drop_table('research_uploads')
