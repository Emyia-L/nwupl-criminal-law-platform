"""Allow private analysis input without inserting a case in the shared catalog."""
from alembic import op
import sqlalchemy as sa

revision = '0007'
down_revision = '0006'
branch_labels = depends_on = None


def upgrade():
    op.alter_column('analysis_sessions','case_id',nullable=True)
    op.alter_column('analysis_sessions','case_version',nullable=True)
    op.create_check_constraint('case_pair','analysis_sessions','(case_id IS NULL) = (case_version IS NULL)')
    op.alter_column('learning_records','target_kind',nullable=True)
    op.create_check_constraint('personal_analysis','learning_records',"target_kind IS NOT NULL OR (analysis_id IS NOT NULL AND activity='analysis' AND target_id=CAST(analysis_id AS varchar) AND target_version=1)")


def downgrade():
    conn = op.get_bind()
    if conn.scalar(sa.text('SELECT EXISTS (SELECT 1 FROM analysis_sessions WHERE case_id IS NULL)')):
        raise RuntimeError('Personal analyses require schema 0007; downgrade would lose data.')
    op.drop_constraint(op.f('ck_learning_records_personal_analysis'),'learning_records',type_='check')
    op.alter_column('learning_records','target_kind',nullable=False)
    op.drop_constraint(op.f('ck_analysis_sessions_case_pair'),'analysis_sessions',type_='check')
    op.alter_column('analysis_sessions','case_version',nullable=False)
    op.alter_column('analysis_sessions','case_id',nullable=False)
