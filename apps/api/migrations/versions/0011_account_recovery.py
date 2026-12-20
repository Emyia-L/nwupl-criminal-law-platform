from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"
branch_labels = depends_on = None

def upgrade():
    op.create_table("account_recovery",
        sa.Column("user_id",sa.String(100),sa.ForeignKey("demo_users.id"),primary_key=True),
        sa.Column("digest",sa.String(64),nullable=False))

def downgrade():
    op.drop_table("account_recovery")
