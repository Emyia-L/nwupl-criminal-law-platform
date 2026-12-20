from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0009"
down_revision = "0008"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "delivery_receipts",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("owner_id", sa.String(100), sa.ForeignKey("demo_users.id"), nullable=False),
        sa.Column("operation", sa.String(120), nullable=False),
        sa.Column("key", sa.String(128), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("payload", JSONB, nullable=False),
        sa.UniqueConstraint("owner_id", "operation", "key"),
    )


def downgrade():
    op.drop_table("delivery_receipts")
