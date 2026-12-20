from alembic import op
from sqlalchemy import MetaData, Table, Column, String
from apps.api.app.storage.class_schema import classroom_tables

revision = "0010"
down_revision = "0009"
branch_labels = depends_on = None


def tables():
    md = MetaData()
    Table("demo_users", md, Column("id", String(100), primary_key=True))
    return classroom_tables(md)


def upgrade():
    for table in tables():
        table.create(op.get_bind())


def downgrade():
    for table in reversed(tables()):
        table.drop(op.get_bind())
