"""Classroom ownership, membership, assignment distribution and review."""
import secrets
from uuid import uuid4

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from .auth import DatabaseAccess, require_teacher
from .errors import ApiFailure
from .storage.models import User, classrooms, members, assignments, submissions

router = APIRouter(prefix="/api/v1/classes", tags=["classrooms"])


class ClassName(BaseModel):
    title: str = Field(min_length=1, max_length=120, pattern=r"\S")


class Join(BaseModel):
    code: str = Field(pattern=r"^[a-zA-Z0-9]{10}$")


class Task(ClassName):
    instructions: str = Field(min_length=1, max_length=12000, pattern=r"\S")


class Answer(BaseModel):
    answer: str = Field(min_length=1, max_length=24000, pattern=r"\S")


class Comment(BaseModel):
    feedback: str = Field(min_length=1, max_length=12000, pattern=r"\S")


def visible_rooms(user):
    q = select(classrooms)
    if user.teacher:
        return q.where(classrooms.c.teacher_id == user.id)
    return q.join(members).where(members.c.student_id == user.id)


async def room_for(db, user, cid):
    room = (await db.execute(visible_rooms(user).where(classrooms.c.id==cid))).mappings().first()
    if not room:
        raise ApiFailure("NOT_FOUND",404,"课堂不存在或不可访问。")
    return room


def require_student(user):
    if user.role != "student":
        raise ApiFailure("FORBIDDEN",403,"仅学生可执行该操作。")


@router.get("")
async def index(access: DatabaseAccess):
    db, user = access
    if user.teacher:
        pending = select(func.count()).select_from(assignments.join(submissions)).where(
            assignments.c.class_id == classrooms.c.id, submissions.c.feedback.is_(None))
    else:
        submitted = select(submissions.c.task_id).where(submissions.c.student_id == user.id)
        pending = select(func.count()).select_from(assignments).where(
            assignments.c.class_id == classrooms.c.id, assignments.c.id.not_in(submitted))
    q = visible_rooms(user).add_columns(pending.scalar_subquery().label("pending"))
    return (await db.execute(q.order_by(classrooms.c.created_at.desc()))).mappings().all()


@router.post("", status_code=201)
async def create(body: ClassName, access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    while True:
        cid = uuid4().hex
        code = secrets.token_hex(5).upper()
        row = (await db.execute(pg_insert(classrooms).values(id=cid, code=code, teacher_id=user.id,
            title=body.title.strip()).on_conflict_do_nothing().returning(classrooms))).mappings().first()
        if row:
            return row


@router.post("/join")
async def join(body: Join, access: DatabaseAccess):
    db, user = access
    require_student(user)
    cid = await db.scalar(select(classrooms.c.id).where(classrooms.c.code==body.code.upper()))
    if not cid:
        raise ApiFailure("NOT_FOUND",404,"课堂号无效。")
    await db.execute(pg_insert(members).values(class_id=cid, student_id=user.id).on_conflict_do_nothing())
    return {"id": cid}


@router.get("/{cid}")
async def details(cid: str, access: DatabaseAccess):
    db, user = access
    room = await room_for(db, user, cid)
    tasks = (await db.execute(select(assignments).where(assignments.c.class_id==cid)
                             .order_by(assignments.c.created_at.desc()))).mappings().all()
    roster = []
    if user.teacher:
        roster = (await db.execute(select(User.id, User.display_name).join(members, members.c.student_id==User.id)
                    .where(members.c.class_id==cid).order_by(User.display_name))).mappings().all()
    q = select(submissions, User.display_name).join(User, submissions.c.student_id==User.id).join(assignments, submissions.c.task_id==assignments.c.id).where(assignments.c.class_id==cid)
    if not user.teacher:
        q = q.where(submissions.c.student_id==user.id)
    return dict(room=room, members=roster, tasks=tasks, submissions=(await db.execute(q)).mappings().all())


@router.post("/{cid}/tasks", status_code=201)
async def assign(cid: str, body: Task, access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    await room_for(db, user, cid)
    tid = uuid4().hex
    await db.execute(insert(assignments).values(id=tid,class_id=cid,title=body.title.strip(),instructions=body.instructions.strip()))
    return {"id":tid}


async def check_task(db,user,cid,tid):
    await room_for(db,user,cid)
    if not await db.scalar(select(assignments.c.id).where(assignments.c.class_id==cid,assignments.c.id==tid)):
        raise ApiFailure("NOT_FOUND",404,"此课堂中没有该任务。")


@router.post("/{cid}/tasks/{tid}/submit", status_code=201)
async def submit(cid: str, tid: str, body: Answer, access: DatabaseAccess):
    db,user = access
    require_student(user)
    await check_task(db,user,cid,tid)
    stored = await db.scalar(pg_insert(submissions).values(task_id=tid,student_id=user.id,answer=body.answer.strip())
        .on_conflict_do_nothing().returning(submissions.c.task_id))
    if not stored:
        raise ApiFailure("INVALID_STATE",409,"该任务已经提交。")
    return {"status":"submitted"}


@router.post("/{cid}/tasks/{tid}/review/{student}")
async def review(cid: str, tid: str, student: str, body: Comment, access: DatabaseAccess):
    db,user = access
    require_teacher(user)
    await check_task(db,user,cid,tid)
    reviewed = await db.scalar(update(submissions).where(and_(submissions.c.task_id==tid, submissions.c.student_id==student))
        .values(feedback=body.feedback.strip(), reviewed_at=func.now()).returning(submissions.c.task_id))
    if not reviewed:
        raise ApiFailure("NOT_FOUND",404,"未找到该学生的提交。")
    return {"status":"reviewed"}

