"""Relational schema for registered accounts and classroom inboxes (migration 0010)."""
from sqlalchemy import Column, DateTime, ForeignKey, String, Table, Text, UniqueConstraint, func


def classroom_tables(metadata):
    def user(key, **kw):
        return Column(key, String(100), ForeignKey("demo_users.id"), nullable=False, **kw)

    def field(key, size, **kw):
        return Column(key, String(size), nullable=False, **kw)

    def stamp(key):
        return Column(key, DateTime(timezone=True), nullable=False, server_default=func.now())

    def room_ref(**kw):
        return Column("class_id", String(32), ForeignKey("classrooms.id"), nullable=False, **kw)

    return (
        Table("account_credentials", metadata, user("user_id", primary_key=True),
              field("username", 64), field("password_hash", 180),
              UniqueConstraint("username", name="account_credentials_username_key")),
        Table("account_sessions", metadata, field("digest", 64, primary_key=True), user("user_id"),
              Column("expires_at", DateTime(timezone=True), nullable=False)),
        Table("classrooms", metadata, field("id", 32, primary_key=True), user("teacher_id"),
              field("title", 120), field("code", 12), stamp("created_at"),
              UniqueConstraint("code", name="classrooms_code_key")),
        Table("class_members", metadata, room_ref(primary_key=True), user("student_id", primary_key=True)),
        Table("class_assignments", metadata, field("id", 32, primary_key=True), room_ref(),
              field("title", 160), Column("instructions", Text, nullable=False), stamp("created_at")),
        Table("class_submissions", metadata,
              Column("task_id", String(32), ForeignKey("class_assignments.id"), primary_key=True),
              user("student_id", primary_key=True), Column("answer", Text, nullable=False), stamp("submitted_at"),
              Column("feedback", Text), Column("reviewed_at", DateTime(timezone=True))),
    )
