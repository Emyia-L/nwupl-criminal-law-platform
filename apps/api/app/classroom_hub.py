"""Interactive Dual-Role Classroom Hub:
1. Classroom CRUD (title, established_on, description) & Student Search/Invitations
2. Courseware Upload (PPT/Word/PDF) & In-App Document/Slide Presenter
3. In-Platform Classroom Sub-Chat (broadcast, batch-selected students, individual, editable)
4. Teaching Task Packages (multi-module items, live progress, 100% auto private feedback to teacher, completion stats)
5. AI Teaching + Task PPT Generator (DeepSeek LLM + pure-Python .pptx file + adopt to resource/task pack or delete)
"""
from __future__ import annotations

import json
import logging
import re
import secrets
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import quote
from uuid import uuid4

import httpx
from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, delete, func, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from starlette.concurrency import run_in_threadpool

from .auth import DatabaseAccess, require_teacher
from .doc_tools import build_pptx_bytes, parse_uploaded_document
from .errors import ApiFailure
from .settings import ROOT
from .storage.hub_schema import (
    account_contacts,
    classroom_invites,
    classroom_messages,
    classroom_meta,
    classroom_resources,
    classroom_task_packs,
    classroom_task_progress,
    teacher_ai_ppts,
)
from .storage.models import User, assignments, classrooms, credentials, members, submissions
from .study.material_course import course

log = logging.getLogger(__name__)

router = APIRouter(prefix='/api/v1/classroom-hub', tags=['classroom-hub'])

CLASS_FILES_DIR = ROOT / 'var' / 'class_files'
AI_PPTS_DIR = ROOT / 'var' / 'ai_ppts'
MAX_UPLOAD_BYTES = 35 * 1024 * 1024  # 35 MB


def _require_student(user) -> None:
    if user.role != 'student':
        raise ApiFailure('FORBIDDEN', 403, '仅学生账号可执行该操作。')


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', '_', name.strip())
    return cleaned[:160] or 'resource.bin'


async def _accessible_room(db, user, cid: str) -> dict:
    q = (
        select(
            classrooms.c.id,
            classrooms.c.teacher_id,
            classrooms.c.title,
            classrooms.c.code,
            classrooms.c.created_at,
            User.display_name.label('teacher_name'),
            func.coalesce(classroom_meta.c.established_on, '').label('established_on'),
            func.coalesce(classroom_meta.c.description, '').label('description'),
        )
        .join(User, User.id == classrooms.c.teacher_id)
        .outerjoin(classroom_meta, classroom_meta.c.class_id == classrooms.c.id)
        .where(classrooms.c.id == cid)
    )
    if user.teacher:
        q = q.where(classrooms.c.teacher_id == user.id)
    else:
        q = q.join(members, members.c.class_id == classrooms.c.id).where(members.c.student_id == user.id)
    room = (await db.execute(q)).mappings().first()
    if not room:
        raise ApiFailure('NOT_FOUND', 404, '班级不存在或您尚未加入该班级。')
    return dict(room)


# ---------------------------------------------------------------------------
# 1. Classroom CRUD & Student Invitations
# ---------------------------------------------------------------------------

class ClassUpsertBody(BaseModel):
    title: str = Field(min_length=1, max_length=120, pattern=r'\S')
    established_on: str = Field(default='', max_length=40)
    description: str = Field(default='', max_length=2000)


class JoinByCodeBody(BaseModel):
    code: str = Field(min_length=4, max_length=20)


class InviteStudentsBody(BaseModel):
    student_ids: list[str] = Field(min_length=1, max_length=100)
    note: str = Field(default='', max_length=500)


class InviteRespondBody(BaseModel):
    accept: bool


@router.get('/classes')
async def list_classes(access: DatabaseAccess):
    db, user = access
    member_cnt = (
        select(func.count())
        .select_from(members)
        .where(members.c.class_id == classrooms.c.id)
        .scalar_subquery()
    )
    res_cnt = (
        select(func.count())
        .select_from(classroom_resources)
        .where(classroom_resources.c.class_id == classrooms.c.id)
        .scalar_subquery()
    )
    pack_cnt = (
        select(func.count())
        .select_from(classroom_task_packs)
        .where(classroom_task_packs.c.class_id == classrooms.c.id)
        .scalar_subquery()
    )
    msg_cnt = (
        select(func.count())
        .select_from(classroom_messages)
        .where(classroom_messages.c.class_id == classrooms.c.id)
        .scalar_subquery()
    )

    q = (
        select(
            classrooms.c.id,
            classrooms.c.teacher_id,
            classrooms.c.title,
            classrooms.c.code,
            classrooms.c.created_at,
            User.display_name.label('teacher_name'),
            func.coalesce(classroom_meta.c.established_on, '').label('established_on'),
            func.coalesce(classroom_meta.c.description, '').label('description'),
            member_cnt.label('member_count'),
            res_cnt.label('resource_count'),
            pack_cnt.label('pack_count'),
            msg_cnt.label('message_count'),
        )
        .join(User, User.id == classrooms.c.teacher_id)
        .outerjoin(classroom_meta, classroom_meta.c.class_id == classrooms.c.id)
    )
    if user.teacher:
        q = q.where(classrooms.c.teacher_id == user.id)
    else:
        q = q.join(members, members.c.class_id == classrooms.c.id).where(members.c.student_id == user.id)

    rows = (await db.execute(q.order_by(classrooms.c.created_at.desc()))).mappings().all()
    return [dict(r) for r in rows]


@router.post('/classes', status_code=201)
async def create_class(body: ClassUpsertBody, access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    established = body.established_on.strip() or datetime.now(timezone.utc).strftime('%Y-%m-%d')
    desc = body.description.strip()

    while True:
        cid = uuid4().hex
        code = secrets.token_hex(5).upper()
        created = (
            await db.execute(
                pg_insert(classrooms)
                .values(id=cid, code=code, teacher_id=user.id, title=body.title.strip())
                .on_conflict_do_nothing()
                .returning(classrooms)
            )
        ).mappings().first()
        if created:
            await db.execute(
                pg_insert(classroom_meta)
                .values(class_id=cid, established_on=established, description=desc)
                .on_conflict_do_update(
                    index_elements=['class_id'],
                    set_={'established_on': established, 'description': desc, 'updated_at': func.now()},
                )
            )
            return {
                **dict(created),
                'teacher_name': user.display_name,
                'established_on': established,
                'description': desc,
                'member_count': 0,
                'resource_count': 0,
                'pack_count': 0,
            }


@router.put('/classes/{cid}')
async def update_class(cid: str, body: ClassUpsertBody, access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    room = await _accessible_room(db, user, cid)
    established = body.established_on.strip() or room['established_on'] or datetime.now(timezone.utc).strftime('%Y-%m-%d')
    desc = body.description.strip()

    await db.execute(
        update(classrooms).where(classrooms.c.id == cid).values(title=body.title.strip())
    )
    await db.execute(
        pg_insert(classroom_meta)
        .values(class_id=cid, established_on=established, description=desc)
        .on_conflict_do_update(
            index_elements=['class_id'],
            set_={'established_on': established, 'description': desc, 'updated_at': func.now()},
        )
    )
    return await _accessible_room(db, user, cid)


@router.delete('/classes/{cid}')
async def delete_class(cid: str, access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    await _accessible_room(db, user, cid)

    task_ids_subq = select(assignments.c.id).where(assignments.c.class_id == cid)
    await db.execute(delete(submissions).where(submissions.c.task_id.in_(task_ids_subq)))
    await db.execute(delete(assignments).where(assignments.c.class_id == cid))
    await db.execute(delete(members).where(members.c.class_id == cid))
    await db.execute(delete(classrooms).where(classrooms.c.id == cid))

    class_dir = CLASS_FILES_DIR / cid
    if class_dir.exists():
        await run_in_threadpool(shutil.rmtree, class_dir, True)
    return {'ok': True, 'deleted_id': cid}


@router.post('/join-code')
async def join_class_by_code(body: JoinByCodeBody, access: DatabaseAccess):
    db, user = access
    _require_student(user)
    clean_code = body.code.strip().upper()
    cid = await db.scalar(select(classrooms.c.id).where(classrooms.c.code == clean_code))
    if not cid:
        raise ApiFailure('NOT_FOUND', 404, '未找到对应课堂号，请核对后重试。')
    await db.execute(
        pg_insert(members).values(class_id=cid, student_id=user.id).on_conflict_do_nothing()
    )
    await db.execute(
        update(classroom_invites)
        .where(classroom_invites.c.class_id == cid, classroom_invites.c.student_id == user.id)
        .values(status='accepted')
    )
    return {'ok': True, 'class_id': cid}


@router.get('/classes/{cid}')
async def get_class_overview(cid: str, access: DatabaseAccess):
    db, user = access
    room = await _accessible_room(db, user, cid)

    if user.teacher:
        roster_rows = (
            await db.execute(
                select(
                    User.id,
                    User.display_name,
                    credentials.c.username,
                    account_contacts.c.phone,
                    account_contacts.c.email,
                )
                .join(members, members.c.student_id == User.id)
                .outerjoin(credentials, credentials.c.user_id == User.id)
                .outerjoin(account_contacts, account_contacts.c.user_id == User.id)
                .where(members.c.class_id == cid)
                .order_by(User.display_name)
            )
        ).mappings().all()
        invite_rows = (
            await db.execute(
                select(
                    classroom_invites.c.id,
                    classroom_invites.c.student_id,
                    classroom_invites.c.note,
                    classroom_invites.c.status,
                    classroom_invites.c.created_at,
                    User.display_name.label('student_name'),
                    account_contacts.c.phone,
                    account_contacts.c.email,
                )
                .join(User, User.id == classroom_invites.c.student_id)
                .outerjoin(account_contacts, account_contacts.c.user_id == User.id)
                .where(classroom_invites.c.class_id == cid)
                .order_by(classroom_invites.c.created_at.desc())
            )
        ).mappings().all()
    else:
        roster_rows = (
            await db.execute(
                select(User.id, User.display_name)
                .join(members, members.c.student_id == User.id)
                .where(members.c.class_id == cid)
                .order_by(User.display_name)
            )
        ).mappings().all()
        invite_rows = []

    res_rows = await _list_resources_summary(db, cid)
    return {
        'room': room,
        'members': [dict(r) for r in roster_rows],
        'invites': [dict(r) for r in invite_rows],
        'resources': res_rows,
    }


@router.get('/classes/{cid}/student-candidates')
async def search_student_candidates(
    cid: str,
    access: DatabaseAccess,
    q: str = Query(default='', max_length=80),
):
    db, user = access
    require_teacher(user)
    await _accessible_room(db, user, cid)

    existing_members = set(
        (await db.execute(select(members.c.student_id).where(members.c.class_id == cid))).scalars().all()
    )
    invite_map = {
        r['student_id']: r['status']
        for r in (
            await db.execute(
                select(classroom_invites.c.student_id, classroom_invites.c.status).where(
                    classroom_invites.c.class_id == cid
                )
            )
        ).mappings().all()
    }

    stmt = (
        select(
            User.id,
            User.display_name,
            credentials.c.username,
            account_contacts.c.phone,
            account_contacts.c.email,
        )
        .outerjoin(credentials, credentials.c.user_id == User.id)
        .outerjoin(account_contacts, account_contacts.c.user_id == User.id)
        .where(User.role == 'student', User.active)
    )
    kw = q.strip().lower()
    if kw:
        like = f'%{kw}%'
        stmt = stmt.where(
            or_(
                func.lower(User.display_name).like(like),
                func.lower(func.coalesce(credentials.c.username, '')).like(like),
                func.lower(func.coalesce(account_contacts.c.phone, '')).like(like),
                func.lower(func.coalesce(account_contacts.c.email, '')).like(like),
            )
        )
    rows = (await db.execute(stmt.order_by(User.display_name).limit(40))).mappings().all()
    return [
        {
            'id': r['id'],
            'display_name': r['display_name'],
            'username': r['username'] or '',
            'phone': r['phone'] or '',
            'email': r['email'] or '',
            'is_member': r['id'] in existing_members,
            'invite_status': 'joined' if r['id'] in existing_members else invite_map.get(r['id'], 'none'),
        }
        for r in rows
    ]


@router.post('/classes/{cid}/invites', status_code=201)
async def invite_students(cid: str, body: InviteStudentsBody, access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    await _accessible_room(db, user, cid)

    existing_members = set(
        (await db.execute(select(members.c.student_id).where(members.c.class_id == cid))).scalars().all()
    )
    valid_students = set(
        (
            await db.execute(
                select(User.id).where(User.id.in_(body.student_ids), User.role == 'student', User.active)
            )
        ).scalars().all()
    )

    sent_count = 0
    for sid in dict.fromkeys(body.student_ids):
        if sid in existing_members or sid not in valid_students:
            continue
        await db.execute(
            pg_insert(classroom_invites)
            .values(
                id=uuid4().hex,
                class_id=cid,
                student_id=sid,
                teacher_id=user.id,
                note=body.note.strip(),
                status='pending',
            )
            .on_conflict_do_update(
                constraint='classroom_invites_class_student_key',
                set_={'note': body.note.strip(), 'status': 'pending', 'created_at': func.now()},
            )
        )
        sent_count += 1

    return {'ok': True, 'invited_count': sent_count}


@router.delete('/classes/{cid}/members/{student_id}')
async def remove_member(cid: str, student_id: str, access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    await _accessible_room(db, user, cid)
    await db.execute(
        delete(members).where(members.c.class_id == cid, members.c.student_id == student_id)
    )
    await db.execute(
        delete(classroom_invites).where(
            classroom_invites.c.class_id == cid, classroom_invites.c.student_id == student_id
        )
    )
    return {'ok': True}


@router.get('/my-invites')
async def list_my_invites(access: DatabaseAccess):
    db, user = access
    if user.teacher:
        return []
    rows = (
        await db.execute(
            select(
                classroom_invites.c.id,
                classroom_invites.c.class_id,
                classroom_invites.c.note,
                classroom_invites.c.status,
                classroom_invites.c.created_at,
                classrooms.c.title.label('class_title'),
                classrooms.c.code.label('class_code'),
                User.display_name.label('teacher_name'),
                func.coalesce(classroom_meta.c.established_on, '').label('established_on'),
                func.coalesce(classroom_meta.c.description, '').label('class_description'),
            )
            .join(classrooms, classrooms.c.id == classroom_invites.c.class_id)
            .join(User, User.id == classrooms.c.teacher_id)
            .outerjoin(classroom_meta, classroom_meta.c.class_id == classrooms.c.id)
            .where(
                classroom_invites.c.student_id == user.id,
                classroom_invites.c.status == 'pending',
            )
            .order_by(classroom_invites.c.created_at.desc())
        )
    ).mappings().all()
    return [dict(r) for r in rows]


@router.post('/my-invites/{invite_id}/respond')
async def respond_to_invite(invite_id: str, body: InviteRespondBody, access: DatabaseAccess):
    db, user = access
    _require_student(user)
    inv = (
        await db.execute(
            select(classroom_invites).where(
                classroom_invites.c.id == invite_id,
                classroom_invites.c.student_id == user.id,
            )
        )
    ).mappings().first()
    if not inv:
        raise ApiFailure('NOT_FOUND', 404, '未找到该班级邀请或邀请已失效。')

    new_status = 'accepted' if body.accept else 'declined'
    await db.execute(
        update(classroom_invites).where(classroom_invites.c.id == invite_id).values(status=new_status)
    )
    if body.accept:
        await db.execute(
            pg_insert(members)
            .values(class_id=inv['class_id'], student_id=user.id)
            .on_conflict_do_nothing()
        )
    return {'ok': True, 'status': new_status, 'class_id': inv['class_id']}


# ---------------------------------------------------------------------------
# 2. Courseware Upload & In-App Document / Slide Presenter
# ---------------------------------------------------------------------------

async def _list_resources_summary(db, cid: str) -> list[dict]:
    rows = (
        await db.execute(
            select(
                classroom_resources.c.id,
                classroom_resources.c.class_id,
                classroom_resources.c.uploader_id,
                classroom_resources.c.title,
                classroom_resources.c.description,
                classroom_resources.c.kind,
                classroom_resources.c.filename,
                classroom_resources.c.mime_type,
                classroom_resources.c.preview_payload,
                classroom_resources.c.created_at,
                User.display_name.label('uploader_name'),
            )
            .join(User, User.id == classroom_resources.c.uploader_id)
            .where(classroom_resources.c.class_id == cid)
            .order_by(classroom_resources.c.created_at.desc())
        )
    ).mappings().all()

    items: list[dict] = []
    for r in rows:
        payload = r['preview_payload'] or {}
        unit_count = (
            payload.get('slide_count')
            or payload.get('page_count')
            or payload.get('section_count')
            or len(payload.get('slides', []))
            or 1
        )
        items.append({
            'id': r['id'],
            'class_id': r['class_id'],
            'uploader_id': r['uploader_id'],
            'uploader_name': r['uploader_name'],
            'title': r['title'],
            'description': r['description'],
            'kind': r['kind'],
            'filename': r['filename'],
            'mime_type': r['mime_type'],
            'format': payload.get('format', 'document'),
            'unit_count': unit_count,
            'created_at': r['created_at'],
        })
    return items


@router.get('/classes/{cid}/resources')
async def list_resources(cid: str, access: DatabaseAccess):
    db, user = access
    await _accessible_room(db, user, cid)
    return await _list_resources_summary(db, cid)


@router.post('/classes/{cid}/resources/upload', status_code=201)
async def upload_resource(
    cid: str,
    access: DatabaseAccess,
    file: UploadFile = File(...),
    title: str = Form(default=''),
    description: str = Form(default=''),
):
    db, user = access
    require_teacher(user)
    await _accessible_room(db, user, cid)

    orig_name = file.filename or 'courseware.pptx'
    ext = Path(orig_name).suffix.lower()
    if ext not in ('.pptx', '.ppt', '.docx', '.doc', '.pdf', '.txt', '.md'):
        raise ApiFailure('VALIDATION_ERROR', 422, '仅支持上传 PPT (.pptx/.ppt)、Word (.docx/.doc)、PDF (.pdf) 或文本讲义。')

    raw = await file.read()
    if not raw:
        raise ApiFailure('VALIDATION_ERROR', 422, '上传的文件内容为空。')
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ApiFailure('VALIDATION_ERROR', 422, '单个课件文件大小请控制在 35MB 以内。')

    rid = uuid4().hex
    safe_name = _safe_filename(orig_name)
    target_dir = CLASS_FILES_DIR / cid
    target_dir.mkdir(parents=True, exist_ok=True)
    disk_path = target_dir / f'{rid}_{safe_name}'
    await run_in_threadpool(disk_path.write_bytes, raw)

    kind, mime_type, preview_payload = await run_in_threadpool(parse_uploaded_document, orig_name, raw)
    clean_title = title.strip() or Path(orig_name).stem[:180] or '课堂教学课件'

    await db.execute(
        insert(classroom_resources).values(
            id=rid,
            class_id=cid,
            uploader_id=user.id,
            title=clean_title,
            description=description.strip(),
            kind=kind,
            filename=orig_name[:240],
            storage_path=str(disk_path),
            mime_type=mime_type,
            preview_payload=preview_payload,
        )
    )

    return {
        'id': rid,
        'title': clean_title,
        'kind': kind,
        'filename': orig_name,
        'preview_payload': preview_payload,
    }


@router.get('/classes/{cid}/resources/{rid}')
async def get_resource_detail(cid: str, rid: str, access: DatabaseAccess):
    db, user = access
    await _accessible_room(db, user, cid)
    row = (
        await db.execute(
            select(classroom_resources, User.display_name.label('uploader_name'))
            .join(User, User.id == classroom_resources.c.uploader_id)
            .where(classroom_resources.c.class_id == cid, classroom_resources.c.id == rid)
        )
    ).mappings().first()
    if not row:
        raise ApiFailure('NOT_FOUND', 404, '未找到该课堂课件资源。')
    data = dict(row)
    data.pop('storage_path', None)
    return data


@router.get('/classes/{cid}/resources/{rid}/raw')
async def stream_resource_raw(
    cid: str,
    rid: str,
    access: DatabaseAccess,
    download: bool = Query(default=False),
):
    db, user = access
    await _accessible_room(db, user, cid)
    row = (
        await db.execute(
            select(classroom_resources).where(
                classroom_resources.c.class_id == cid,
                classroom_resources.c.id == rid,
            )
        )
    ).mappings().first()
    if not row:
        raise ApiFailure('NOT_FOUND', 404, '未找到该课堂课件资源。')

    storage_path = Path(row['storage_path']) if row['storage_path'] else None
    if not storage_path or not storage_path.exists():
        # If this is an AI PPT resource without disk cache, rebuild .pptx on the fly!
        payload = row['preview_payload'] or {}
        if payload.get('format') == 'slides':
            pptx_bytes = await run_in_threadpool(
                build_pptx_bytes, {'title': row['title'], 'slides': payload.get('slides', [])}
            )
            encoded = quote(row['filename'] or f"{row['title']}.pptx")
            disp = 'attachment' if download else 'inline'
            return Response(
                content=pptx_bytes,
                media_type='application/vnd.openxmlformats-officedocument.presentationml.presentation',
                headers={'Content-Disposition': f"{disp}; filename*=UTF-8''{encoded}"},
            )
        raise ApiFailure('NOT_FOUND', 404, '课件原文件不存在。')

    encoded = quote(row['filename'])
    disp = 'attachment' if download else 'inline'
    return FileResponse(
        path=storage_path,
        media_type=row['mime_type'] or 'application/octet-stream',
        headers={'Content-Disposition': f"{disp}; filename*=UTF-8''{encoded}"},
    )


@router.delete('/classes/{cid}/resources/{rid}')
async def delete_resource(cid: str, rid: str, access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    await _accessible_room(db, user, cid)
    row = (
        await db.execute(
            select(classroom_resources).where(
                classroom_resources.c.class_id == cid,
                classroom_resources.c.id == rid,
            )
        )
    ).mappings().first()
    if not row:
        raise ApiFailure('NOT_FOUND', 404, '未找到该课件资源。')
    await db.execute(delete(classroom_resources).where(classroom_resources.c.id == rid))
    if row['storage_path']:
        p = Path(row['storage_path'])
        if p.exists() and str(CLASS_FILES_DIR) in str(p):
            await run_in_threadpool(p.unlink, True)
    return {'ok': True}


# ---------------------------------------------------------------------------
# 3. In-Platform Classroom Sub-Chat (Broadcast / Batch / Individual / Edit)
# ---------------------------------------------------------------------------

class SendMessageBody(BaseModel):
    recipient_ids: list[str] = Field(default_factory=list, max_length=200)
    content: str = Field(min_length=1, max_length=4000, pattern=r'\S')


class EditMessageBody(BaseModel):
    content: str = Field(min_length=1, max_length=4000, pattern=r'\S')


@router.get('/classes/{cid}/messages')
async def list_messages(cid: str, access: DatabaseAccess):
    db, user = access
    await _accessible_room(db, user, cid)

    Sender = User.__table__.alias('sender_u')
    Recipient = User.__table__.alias('recipient_u')

    q = (
        select(
            classroom_messages.c.id,
            classroom_messages.c.class_id,
            classroom_messages.c.sender_id,
            classroom_messages.c.recipient_id,
            classroom_messages.c.content,
            classroom_messages.c.msg_type,
            classroom_messages.c.edited_at,
            classroom_messages.c.created_at,
            Sender.c.display_name.label('sender_name'),
            Sender.c.role.label('sender_role'),
            Recipient.c.display_name.label('recipient_name'),
        )
        .join(Sender, Sender.c.id == classroom_messages.c.sender_id)
        .outerjoin(Recipient, Recipient.c.id == classroom_messages.c.recipient_id)
        .where(classroom_messages.c.class_id == cid)
    )
    if not user.teacher:
        q = q.where(
            or_(
                classroom_messages.c.recipient_id.is_(None),
                classroom_messages.c.sender_id == user.id,
                classroom_messages.c.recipient_id == user.id,
            )
        )

    rows = (await db.execute(q.order_by(classroom_messages.c.created_at.asc()).limit(300))).mappings().all()
    return [dict(r) for r in rows]


@router.post('/classes/{cid}/messages', status_code=201)
async def send_message(cid: str, body: SendMessageBody, access: DatabaseAccess):
    db, user = access
    room = await _accessible_room(db, user, cid)
    clean_text = body.content.strip()
    created_ids: list[str] = []

    if user.teacher:
        targets = [sid.strip() for sid in dict.fromkeys(body.recipient_ids) if sid.strip()]
        if not targets:
            mid = uuid4().hex
            await db.execute(
                insert(classroom_messages).values(
                    id=mid,
                    class_id=cid,
                    sender_id=user.id,
                    recipient_id=None,
                    content=clean_text,
                    msg_type='broadcast',
                )
            )
            created_ids.append(mid)
        else:
            valid_members = set(
                (
                    await db.execute(
                        select(members.c.student_id).where(
                            members.c.class_id == cid, members.c.student_id.in_(targets)
                        )
                    )
                ).scalars().all()
            )
            if not valid_members:
                raise ApiFailure('VALIDATION_ERROR', 422, '所选接收学生不在当前班级内。')
            for sid in targets:
                if sid not in valid_members:
                    continue
                mid = uuid4().hex
                await db.execute(
                    insert(classroom_messages).values(
                        id=mid,
                        class_id=cid,
                        sender_id=user.id,
                        recipient_id=sid,
                        content=clean_text,
                        msg_type='direct',
                    )
                )
                created_ids.append(mid)
    else:
        # Student sends private message to classroom teacher (or broadcasts if empty? Keep private to teacher or class thread)
        target_id = room['teacher_id']
        if body.recipient_ids and body.recipient_ids[0] == '__ALL__':
            target_id = None
            mtype = 'chat'
        else:
            mtype = 'direct'
        mid = uuid4().hex
        await db.execute(
            insert(classroom_messages).values(
                id=mid,
                class_id=cid,
                sender_id=user.id,
                recipient_id=target_id,
                content=clean_text,
                msg_type=mtype,
            )
        )
        created_ids.append(mid)

    return {'ok': True, 'message_ids': created_ids}


@router.put('/classes/{cid}/messages/{mid}')
async def edit_message(cid: str, mid: str, body: EditMessageBody, access: DatabaseAccess):
    db, user = access
    await _accessible_room(db, user, cid)
    msg = (
        await db.execute(
            select(classroom_messages).where(
                classroom_messages.c.class_id == cid, classroom_messages.c.id == mid
            )
        )
    ).mappings().first()
    if not msg:
        raise ApiFailure('NOT_FOUND', 404, '未找到该消息。')
    if msg['sender_id'] != user.id:
        raise ApiFailure('FORBIDDEN', 403, '仅可编辑本人发送的消息内容。')
    if msg['msg_type'] == 'task_feedback':
        raise ApiFailure('FORBIDDEN', 403, '系统自动生成的任务完成回执不可修改。')

    await db.execute(
        update(classroom_messages)
        .where(classroom_messages.c.id == mid)
        .values(content=body.content.strip(), edited_at=func.now())
    )
    return {'ok': True}


@router.delete('/classes/{cid}/messages/{mid}')
async def delete_message(cid: str, mid: str, access: DatabaseAccess):
    db, user = access
    await _accessible_room(db, user, cid)
    msg = (
        await db.execute(
            select(classroom_messages).where(
                classroom_messages.c.class_id == cid, classroom_messages.c.id == mid
            )
        )
    ).mappings().first()
    if not msg:
        raise ApiFailure('NOT_FOUND', 404, '未找到该消息。')
    if msg['sender_id'] != user.id and not user.teacher:
        raise ApiFailure('FORBIDDEN', 403, '无权撤回他人消息。')
    await db.execute(delete(classroom_messages).where(classroom_messages.c.id == mid))
    return {'ok': True}


# ---------------------------------------------------------------------------
# 4. Teaching Task Packages & Automatic Completion Feedback + Stats
# ---------------------------------------------------------------------------

TaskItemKind = Literal['crime_read', 'case_read', 'legal_source', 'moot_court', 'courseware']


class TaskItemModel(BaseModel):
    id: str = Field(default='', max_length=64)
    kind: TaskItemKind
    title: str = Field(min_length=1, max_length=240)
    subtitle: str = Field(default='', max_length=300)
    target_route: str = Field(default='', max_length=600)
    external_url: str = Field(default='', max_length=1000)
    ref_id: str = Field(default='', max_length=120)
    meta: dict = Field(default_factory=dict)


class CreateTaskPackBody(BaseModel):
    title: str = Field(min_length=1, max_length=200, pattern=r'\S')
    description: str = Field(default='', max_length=2000)
    items: list[TaskItemModel] = Field(min_length=1, max_length=40)


class ToggleTaskProgressBody(BaseModel):
    item_id: str = Field(min_length=1, max_length=64)
    completed: bool = True


@router.get('/classes/{cid}/task-packs')
async def list_task_packs(cid: str, access: DatabaseAccess):
    db, user = access
    await _accessible_room(db, user, cid)

    packs = (
        await db.execute(
            select(classroom_task_packs)
            .where(classroom_task_packs.c.class_id == cid)
            .order_by(classroom_task_packs.c.created_at.desc())
        )
    ).mappings().all()

    if not packs:
        return []

    pack_ids = [p['id'] for p in packs]
    member_total = await db.scalar(
        select(func.count()).select_from(members).where(members.c.class_id == cid)
    ) or 0

    if user.teacher:
        prog_rows = (
            await db.execute(
                select(classroom_task_progress).where(classroom_task_progress.c.pack_id.in_(pack_ids))
            )
        ).mappings().all()
        by_pack: dict[str, list[dict]] = {}
        for pr in prog_rows:
            by_pack.setdefault(pr['pack_id'], []).append(dict(pr))

        out = []
        for p in packs:
            items = p['items'] or []
            total_items = max(len(items), 1)
            records = by_pack.get(p['id'], [])
            completed_students = sum(1 for r in records if r['completed_all'])
            sum_pct = sum(min(100, round(len(r['completed_item_ids'] or []) * 100 / total_items)) for r in records)
            avg_pct = round(sum_pct / member_total) if member_total > 0 else 0
            out.append({
                **dict(p),
                'total_count': len(items),
                'member_count': member_total,
                'completed_student_count': completed_students,
                'avg_progress_pct': avg_pct,
            })
        return out

    # Student view
    my_rows = {
        r['pack_id']: dict(r)
        for r in (
            await db.execute(
                select(classroom_task_progress).where(
                    classroom_task_progress.c.pack_id.in_(pack_ids),
                    classroom_task_progress.c.student_id == user.id,
                )
            )
        ).mappings().all()
    }

    out = []
    for p in packs:
        items = p['items'] or []
        valid_ids = {it.get('id') for it in items if it.get('id')}
        prog = my_rows.get(p['id'])
        done_ids = [i for i in (prog['completed_item_ids'] if prog else []) if i in valid_ids]
        total_cnt = len(valid_ids)
        pct = round(len(done_ids) * 100 / total_cnt) if total_cnt > 0 else 100
        out.append({
            **dict(p),
            'completed_item_ids': done_ids,
            'completed_count': len(done_ids),
            'total_count': total_cnt,
            'progress_pct': pct,
            'completed_all': bool(prog and prog['completed_all']) or (total_cnt > 0 and len(done_ids) == total_cnt),
            'feedback_sent': bool(prog and prog['feedback_sent']),
        })
    return out


@router.post('/classes/{cid}/task-packs', status_code=201)
async def create_task_pack(cid: str, body: CreateTaskPackBody, access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    await _accessible_room(db, user, cid)

    normalized_items = []
    for idx, it in enumerate(body.items, start=1):
        item_dict = it.model_dump()
        if not item_dict['id']:
            item_dict['id'] = f'item_{idx}_{uuid4().hex[:8]}'
        normalized_items.append(item_dict)

    pid = uuid4().hex
    clean_title = body.title.strip()
    await db.execute(
        insert(classroom_task_packs).values(
            id=pid,
            class_id=cid,
            teacher_id=user.id,
            title=clean_title,
            description=body.description.strip(),
            items=normalized_items,
        )
    )
    # Post broadcast notification in class chat
    await db.execute(
        insert(classroom_messages).values(
            id=uuid4().hex,
            class_id=cid,
            sender_id=user.id,
            recipient_id=None,
            content=f'【新发布教学任务包】《{clean_title}》（共 {len(normalized_items)} 项研习任务），请同学们前往「教学任务包」栏目按序完成。',
            msg_type='pack_notice',
        )
    )
    return {'id': pid, 'title': clean_title, 'items': normalized_items}


@router.delete('/classes/{cid}/task-packs/{pid}')
async def delete_task_pack(cid: str, pid: str, access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    await _accessible_room(db, user, cid)
    await db.execute(
        delete(classroom_task_packs).where(
            classroom_task_packs.c.class_id == cid, classroom_task_packs.c.id == pid
        )
    )
    return {'ok': True}


@router.post('/classes/{cid}/task-packs/{pid}/progress')
async def update_task_progress(
    cid: str,
    pid: str,
    body: ToggleTaskProgressBody,
    access: DatabaseAccess,
):
    db, user = access
    _require_student(user)
    room = await _accessible_room(db, user, cid)

    pack = (
        await db.execute(
            select(classroom_task_packs).where(
                classroom_task_packs.c.class_id == cid,
                classroom_task_packs.c.id == pid,
            )
        )
    ).mappings().first()
    if not pack:
        raise ApiFailure('NOT_FOUND', 404, '未找到该教学任务包。')

    items = pack['items'] or []
    valid_ids = [it.get('id') for it in items if it.get('id')]
    if body.item_id not in valid_ids:
        raise ApiFailure('VALIDATION_ERROR', 422, '任务项编号无效。')

    existing = (
        await db.execute(
            select(classroom_task_progress)
            .where(
                classroom_task_progress.c.pack_id == pid,
                classroom_task_progress.c.student_id == user.id,
            )
            .with_for_update()
        )
    ).mappings().first()

    done_set = {i for i in (existing['completed_item_ids'] if existing else []) if i in valid_ids}
    if body.completed:
        done_set.add(body.item_id)
    else:
        done_set.discard(body.item_id)

    ordered_done = [i for i in valid_ids if i in done_set]
    completed_all = len(ordered_done) == len(valid_ids) and len(valid_ids) > 0
    already_sent = bool(existing and existing['feedback_sent'])
    trigger_feedback = completed_all and not already_sent
    new_feedback_sent = already_sent or trigger_feedback

    await db.execute(
        pg_insert(classroom_task_progress)
        .values(
            pack_id=pid,
            student_id=user.id,
            completed_item_ids=ordered_done,
            completed_all=completed_all,
            feedback_sent=new_feedback_sent,
        )
        .on_conflict_do_update(
            index_elements=['pack_id', 'student_id'],
            set_={
                'completed_item_ids': ordered_done,
                'completed_all': completed_all,
                'feedback_sent': new_feedback_sent,
                'updated_at': func.now(),
            },
        )
    )

    if trigger_feedback:
        summary_titles = '、'.join(f"「{it.get('title', '')[:32]}」" for it in items[:5])
        if len(items) > 5:
            summary_titles += f' 等共 {len(items)} 项'
        feedback_content = (
            f"【教学任务包完成反馈】学生「{user.display_name}」已全部完成课堂教学任务包《{pack['title']}》"
            f"（进度 {len(ordered_done)}/{len(valid_ids)}，100%）：包含 {summary_titles}。"
        )
        await db.execute(
            insert(classroom_messages).values(
                id=uuid4().hex,
                class_id=cid,
                sender_id=user.id,
                recipient_id=room['teacher_id'],
                content=feedback_content,
                msg_type='task_feedback',
            )
        )

    pct = round(len(ordered_done) * 100 / len(valid_ids)) if valid_ids else 100
    return {
        'pack_id': pid,
        'completed_item_ids': ordered_done,
        'completed_count': len(ordered_done),
        'total_count': len(valid_ids),
        'progress_pct': pct,
        'completed_all': completed_all,
        'feedback_sent': new_feedback_sent,
        'auto_feedback_triggered': trigger_feedback,
    }


@router.get('/classes/{cid}/task-stats')
async def get_task_completion_stats(cid: str, access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    await _accessible_room(db, user, cid)

    roster = (
        await db.execute(
            select(User.id, User.display_name)
            .join(members, members.c.student_id == User.id)
            .where(members.c.class_id == cid)
            .order_by(User.display_name)
        )
    ).mappings().all()

    packs = (
        await db.execute(
            select(classroom_task_packs)
            .where(classroom_task_packs.c.class_id == cid)
            .order_by(classroom_task_packs.c.created_at.desc())
        )
    ).mappings().all()

    if not packs:
        return {'student_count': len(roster), 'packs': []}

    pack_ids = [p['id'] for p in packs]
    prog_rows = (
        await db.execute(
            select(classroom_task_progress).where(classroom_task_progress.c.pack_id.in_(pack_ids))
        )
    ).mappings().all()

    prog_lookup: dict[tuple[str, str], dict] = {
        (r['pack_id'], r['student_id']): dict(r) for r in prog_rows
    }

    pack_stats = []
    for p in packs:
        items = p['items'] or []
        valid_ids = {it.get('id') for it in items if it.get('id')}
        total_cnt = len(valid_ids)

        student_rows = []
        completed_students = 0
        for st in roster:
            rec = prog_lookup.get((p['id'], st['id']))
            done_ids = [i for i in (rec['completed_item_ids'] if rec else []) if i in valid_ids]
            pct = round(len(done_ids) * 100 / total_cnt) if total_cnt > 0 else 100
            is_done = total_cnt > 0 and len(done_ids) == total_cnt
            if is_done:
                completed_students += 1
            student_rows.append({
                'student_id': st['id'],
                'display_name': st['display_name'],
                'completed_count': len(done_ids),
                'total_count': total_cnt,
                'progress_pct': pct,
                'completed_all': is_done,
                'feedback_sent': bool(rec and rec['feedback_sent']),
                'completed_item_ids': done_ids,
                'updated_at': rec['updated_at'] if rec else None,
            })

        rate = round(completed_students * 100 / len(roster)) if roster else 0
        pack_stats.append({
            'pack_id': p['id'],
            'title': p['title'],
            'description': p['description'],
            'created_at': p['created_at'],
            'items': items,
            'total_items': total_cnt,
            'total_students': len(roster),
            'completed_students': completed_students,
            'completion_rate': rate,
            'students': student_rows,
        })

    return {
        'student_count': len(roster),
        'packs': pack_stats,
    }


# ---------------------------------------------------------------------------
# 5. AI Teaching + Task PPT Generator for Teachers
# ---------------------------------------------------------------------------

class GenerateAiPptBody(BaseModel):
    chapter_id: str = Field(default='', max_length=80)
    crime_id: str = Field(default='', max_length=120)
    topic_label: str = Field(default='', max_length=200)
    case_id: str = Field(default='', max_length=120)
    case_summary: str = Field(default='', max_length=3000)
    legal_materials: list[str] = Field(default_factory=list, max_length=12)
    teaching_goal: str = Field(default='', max_length=1000)


class AdoptAiPptBody(BaseModel):
    class_id: str = Field(min_length=1, max_length=64)
    mode: Literal['publish_resource', 'add_to_task_pack'] = 'publish_resource'
    task_pack_title: str = Field(default='', max_length=200)
    existing_pack_id: str = Field(default='', max_length=64)


def _lookup_course_context(chapter_id: str, crime_id: str, case_id: str) -> dict:
    data = course()
    ch_title = ''
    crime_name = ''
    article_label = ''
    case_title = ''
    case_court = ''

    for ch in data.get('chapters', []):
        if chapter_id and ch['id'] == chapter_id:
            ch_title = f"第{ch['number']}章 {ch['title']}"
        for g in ch.get('crime_groups', []):
            for c in g.get('crimes', []):
                if crime_id and c['id'] == crime_id:
                    crime_name = c['name']
                    article_label = c.get('article_label', '')
                    if not ch_title:
                        ch_title = f"第{ch['number']}章 {ch['title']}"
        for cs in ch.get('cases', []):
            if case_id and cs['id'] == case_id:
                case_title = cs.get('title', '')
                case_court = cs.get('court', '')
    return {
        'chapter_title': ch_title,
        'crime_name': crime_name,
        'article_label': article_label,
        'case_title': case_title,
        'case_court': case_court,
    }


def _fallback_ppt_deck(ctx: dict, body: GenerateAiPptBody) -> dict:
    subject = ctx['crime_name'] or body.topic_label.strip() or ctx['chapter_title'] or '刑法分论核心罪名专题'
    article = f"（{ctx['article_label']}）" if ctx['article_label'] else ''
    case_headline = ctx['case_title'] or (body.case_summary.strip()[:42] + '…' if body.case_summary.strip() else f'{subject}典型司法判例')
    mat_lines = [m.strip() for m in body.legal_materials if m.strip()] or [
        f'《中华人民共和国刑法》{ctx["article_label"] or "相关分则条文"}及修正案规范演变',
        f'最高人民法院、最高人民检察院关于办理{subject}刑事案件适用法律若干问题的解释',
        '权威法学期刊专题文献与指导性案例裁判要旨对照',
    ]
    goal_line = body.teaching_goal.strip() or f'准确把握{subject}的保护法益、构成要件、罪名界分与庭审控辩论证方法。'

    slides = [
        {
            'index': 1,
            'title': f'{subject}{article} · 教学精讲与任务导学',
            'bullets': [
                f'所属体系：{ctx["chapter_title"] or "刑法分论专题研习"}',
                f'教学目标：{goal_line}',
                f'研习路径：规范原文精读 → 构成要件拆解 → 判例文献印证 → 模拟法庭实训',
            ],
            'task_prompt': f'课前准备：通读平台「罪名学习」模块中 {subject} 的未拆解原文与专题精讲。',
        },
        {
            'index': 2,
            'title': f'{subject}的法条结构与保护法益',
            'bullets': [
                f'条文定位：聚焦刑法分则{article or "核心条文"}的罪状表述与法定刑梯度配置',
                '法益识别：厘清本罪所保护的核心法益与次级法益，以此指导构成要件的实质解释',
                '罪状类型：辨析叙明罪状、空白罪状或引证罪状中的规范构成要件要素',
            ],
            'task_prompt': '对照法条原文，标出本罪基本犯与加重犯（结果加重/情节加重）的规范分界点。',
        },
        {
            'index': 3,
            'title': '客观构成要件：行为、对象与因果归责',
            'bullets': [
                f'实行行为：{subject}定型化实行行为的着手标准与法益侵害紧迫性判断',
                '行为对象与结果：特定行为对象的法律属性认定，以及既遂与未遂的形态界分',
                '结果归属：介入因素情形下相当因果关系与客观归责标准的司法适用',
            ],
            'task_prompt': '',
        },
        {
            'index': 4,
            'title': '主观构成要件与违法阻却事由审查',
            'bullets': [
                '故意内容：行为人对客观构成要件事实的明知程度与意志因素（直接故意/间接故意）',
                '特定目的：审查是否要求“以非法占有为目的”或其他超过的主观要素及其推定规则',
                '出罪通道：正当防卫、被害人承诺或行政前置违法性阻却的实务抗辩空间',
            ],
            'task_prompt': '',
        },
        {
            'index': 5,
            'title': '司法认定难点与易混淆罪名界分',
            'bullets': [
                f'此罪与彼罪：{subject}与相邻章节相似罪名在行为手段、侵犯法益上的实质区分',
                '罪数形态：想象竞合犯、法条竞合与牵连犯在量刑评价上的处断原则',
                '共同犯罪：帮助犯、教唆犯与正犯在复杂实务场景中的作用划分',
            ],
            'task_prompt': f'绘制一张{subject}与最易混淆罪名的三维度对比简表。',
        },
        {
            'index': 6,
            'title': f'实务案例精析：{case_headline[:36]}',
            'bullets': [
                f'案件来源：{ctx["case_court"] or "司法实务典型裁判 / 近期新发案例"}',
                f'核心案情：{body.case_summary.strip()[:140] if body.case_summary.strip() else "围绕客观行为定性、证据链闭合及主观明知推定展开控辩交锋。"}',
                '裁判要旨：从证据采信到构成要件涵摄的三段论说理路径拆解',
            ],
            'task_prompt': '前往「案例资料 / 案例分析」模块完整阅览关联判例的裁判说理部分。',
        },
        {
            'index': 7,
            'title': '检索法规与前沿学术文献导读',
            'bullets': mat_lines[:4],
            'task_prompt': '结合「法律检索」模块链接的权威法规或知网文献，提炼 2 条核心解释论依据。',
        },
        {
            'index': 8,
            'title': '课堂教学任务包与模拟法庭实训指令',
            'bullets': [
                f'任务一【罪名与法条研读】：完成「罪名学习」中 {subject} 的原文与要点精读',
                f'任务二【判例与文献精析】：研读《{case_headline[:26]}》及配套检索文献',
                '任务三【模拟法庭对抗演练】：以本案为蓝本进入「模拟法庭」，分别从公诉人指控与辩护人质证角度完成一轮完整庭审并提交评价记录',
            ],
            'task_prompt': '请在课堂「教学任务包」中逐项打卡完成，全部完成后系统将自动向任课教师回传完成反馈。',
        },
    ]
    return {
        'title': f'《{subject}》教学与实训专题课件',
        'subtitle': f'{ctx["chapter_title"] or "刑法学分论"} · 理论精讲 + 案例检索 + 任务实训',
        'slides': slides,
    }


def _extract_json_obj(raw_text: str) -> dict | None:
    cleaned = raw_text.strip()
    cleaned = re.sub(r'^```(?:json)?\s*', '', cleaned)
    cleaned = re.sub(r'\s*```$', '', cleaned)
    start = cleaned.find('{')
    end = cleaned.rfind('}')
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        return json.loads(cleaned[start:end + 1])
    except Exception:
        return None


async def _generate_deck_with_llm(request: Request, ctx: dict, body: GenerateAiPptBody) -> dict:
    settings = request.app.state.settings
    api_key = settings.llm_api_key or settings.assistant_api_key
    base_url = (settings.llm_base_url or settings.assistant_api_base_url or '').strip().rstrip('/')
    model_name = settings.llm_model or settings.assistant_model or 'deepseek-flash'

    fallback = _fallback_ppt_deck(ctx, body)
    if not api_key or not base_url:
        return fallback

    if base_url.endswith('/chat/completions'):
        endpoint = base_url
    elif base_url.endswith('/v1'):
        endpoint = f'{base_url}/chat/completions'
    else:
        endpoint = f'{base_url}/v1/chat/completions'

    subject = ctx['crime_name'] or body.topic_label.strip() or ctx['chapter_title'] or '刑法专题'
    sys_prompt = (
        '你是西北政法大学刑法学课程教学设计专家。请根据教师选定的罪名/章节、结合案情以及检索到的法律材料，'
        '生成一份兼具【课堂深度讲授】与【学生教学任务要求】的 8 页 PPT 结构化课件 JSON。\n'
        '必须严格只输出合法 JSON 对象，格式如下：\n'
        '{\n'
        '  "title": "课件主标题",\n'
        '  "subtitle": "副标题",\n'
        '  "slides": [\n'
        '    {\n'
        '      "index": 1,\n'
        '      "title": "本页标题（简明有力）",\n'
        '      "bullets": ["核心讲授要点1", "核心讲授要点2", "核心讲授要点3"],\n'
        '      "speaker_notes": "教师讲授提示",\n'
        '      "task_prompt": "本页关联的学生研习任务提示（无则填空字符串）"\n'
        '    }\n'
        '  ]\n'
        '}\n'
        '要求：共 8 页，涵盖：(1)专题导学与法益定位 (2)法条原文解构 (3)客观构成要件 (4)主观要件与违法阻却 '
        '(5)易混淆罪名界分 (6)结合案情深度解构 (7)检索法规/文献前沿评析 (8)课堂教学任务单（明确要求学生完成的罪名阅读、案例研读与模拟法庭演练任务）。'
    )
    user_prompt = (
        f"章节：{ctx['chapter_title'] or '未指定'}\n"
        f"选定罪名/主题：{subject} {ctx['article_label']}\n"
        f"关联案例：{ctx['case_title']} {ctx['case_court']}\n"
        f"案情摘要：{body.case_summary.strip() or '请结合该罪典型司法实务案情展开'}\n"
        f"检索法律材料/近期案件：{json.dumps(body.legal_materials, ensure_ascii=False)}\n"
        f"教师补充教学要求：{body.teaching_goal.strip() or '讲清构成要件与实务争点，并布置配套教学任务'}\n"
    )

    try:
        async with httpx.AsyncClient(timeout=38.0, trust_env=settings.llm_trust_env) as client:
            resp = await client.post(
                endpoint,
                headers={
                    'Authorization': f'Bearer {api_key.get_secret_value()}',
                    'Content-Type': 'application/json',
                },
                json={
                    'model': model_name,
                    'messages': [
                        {'role': 'system', 'content': sys_prompt},
                        {'role': 'user', 'content': user_prompt},
                    ],
                    'temperature': 0.35,
                },
            )
            resp.raise_for_status()
            raw_reply = resp.json()['choices'][0]['message']['content']
            parsed = _extract_json_obj(raw_reply)
            if parsed and isinstance(parsed.get('slides'), list) and len(parsed['slides']) >= 4:
                slides = []
                for i, s in enumerate(parsed['slides'][:12], start=1):
                    slides.append({
                        'index': i,
                        'title': str(s.get('title', f'第 {i} 页'))[:140],
                        'bullets': [str(b).strip() for b in (s.get('bullets') or []) if str(b).strip()][:7],
                        'speaker_notes': str(s.get('speaker_notes', '') or '')[:1000],
                        'task_prompt': str(s.get('task_prompt', '') or '')[:260],
                    })
                return {
                    'title': str(parsed.get('title') or fallback['title'])[:180],
                    'subtitle': str(parsed.get('subtitle') or fallback['subtitle'])[:220],
                    'slides': slides,
                }
    except Exception as exc:
        log.warning('AI PPT generation fell back to structured template: type=%s', type(exc).__name__)
    return fallback


@router.get('/ai-ppts')
async def list_ai_ppts(access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    rows = (
        await db.execute(
            select(teacher_ai_ppts)
            .where(teacher_ai_ppts.c.teacher_id == user.id)
            .order_by(teacher_ai_ppts.c.created_at.desc())
            .limit(40)
        )
    ).mappings().all()
    out = []
    for r in rows:
        payload = r['deck_payload'] or {}
        out.append({
            'id': r['id'],
            'title': r['title'],
            'status': r['status'],
            'created_at': r['created_at'],
            'slide_count': len(payload.get('slides', [])),
            'deck_payload': payload,
        })
    return out


@router.post('/ai-ppts/generate', status_code=201)
async def generate_ai_ppt(body: GenerateAiPptBody, request: Request, access: DatabaseAccess):
    db, user = access
    require_teacher(user)

    ctx = await run_in_threadpool(_lookup_course_context, body.chapter_id, body.crime_id, body.case_id)
    deck = await _generate_deck_with_llm(request, ctx, body)
    deck['context'] = {
        **ctx,
        'chapter_id': body.chapter_id,
        'crime_id': body.crime_id,
        'case_id': body.case_id,
    }
    deck['format'] = 'slides'
    deck['slide_count'] = len(deck.get('slides', []))

    ppt_id = uuid4().hex
    AI_PPTS_DIR.mkdir(parents=True, exist_ok=True)
    pptx_file = AI_PPTS_DIR / f'{ppt_id}.pptx'
    pptx_bytes = await run_in_threadpool(build_pptx_bytes, deck)
    await run_in_threadpool(pptx_file.write_bytes, pptx_bytes)

    await db.execute(
        insert(teacher_ai_ppts).values(
            id=ppt_id,
            teacher_id=user.id,
            title=deck['title'][:200],
            deck_payload=deck,
            pptx_path=str(pptx_file),
            status='draft',
        )
    )
    return {
        'id': ppt_id,
        'title': deck['title'],
        'status': 'draft',
        'slide_count': deck['slide_count'],
        'deck_payload': deck,
    }


@router.get('/ai-ppts/{ppt_id}/download')
async def download_ai_ppt(ppt_id: str, access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    row = (
        await db.execute(
            select(teacher_ai_ppts).where(
                teacher_ai_ppts.c.id == ppt_id,
                teacher_ai_ppts.c.teacher_id == user.id,
            )
        )
    ).mappings().first()
    if not row:
        raise ApiFailure('NOT_FOUND', 404, '未找到该 AI 生成课件。')

    filename = _safe_filename(f"{row['title']}.pptx")
    encoded = quote(filename)
    disk = Path(row['pptx_path']) if row['pptx_path'] else None
    if disk and disk.exists():
        return FileResponse(
            path=disk,
            media_type='application/vnd.openxmlformats-officedocument.presentationml.presentation',
            headers={'Content-Disposition': f"attachment; filename*=UTF-8''{encoded}"},
        )
    raw = await run_in_threadpool(build_pptx_bytes, row['deck_payload'] or {'title': row['title'], 'slides': []})
    return Response(
        content=raw,
        media_type='application/vnd.openxmlformats-officedocument.presentationml.presentation',
        headers={'Content-Disposition': f"attachment; filename*=UTF-8''{encoded}"},
    )


@router.delete('/ai-ppts/{ppt_id}')
async def delete_ai_ppt(ppt_id: str, access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    row = (
        await db.execute(
            select(teacher_ai_ppts).where(
                teacher_ai_ppts.c.id == ppt_id,
                teacher_ai_ppts.c.teacher_id == user.id,
            )
        )
    ).mappings().first()
    if not row:
        raise ApiFailure('NOT_FOUND', 404, '未找到该 AI 生成课件。')
    await db.execute(delete(teacher_ai_ppts).where(teacher_ai_ppts.c.id == ppt_id))
    if row['pptx_path']:
        p = Path(row['pptx_path'])
        if p.exists():
            await run_in_threadpool(p.unlink, True)
    return {'ok': True}


@router.post('/ai-ppts/{ppt_id}/adopt', status_code=201)
async def adopt_ai_ppt(ppt_id: str, body: AdoptAiPptBody, access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    await _accessible_room(db, user, body.class_id)

    row = (
        await db.execute(
            select(teacher_ai_ppts).where(
                teacher_ai_ppts.c.id == ppt_id,
                teacher_ai_ppts.c.teacher_id == user.id,
            )
        )
    ).mappings().first()
    if not row:
        raise ApiFailure('NOT_FOUND', 404, '未找到该 AI 生成课件。')

    deck = row['deck_payload'] or {}
    rid = uuid4().hex
    filename = _safe_filename(f"{row['title']}.pptx")

    # Copy .pptx into class files directory so deleting draft never breaks classroom resource
    target_dir = CLASS_FILES_DIR / body.class_id
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / f'{rid}_{filename}'
    src_path = Path(row['pptx_path']) if row['pptx_path'] else None
    if src_path and src_path.exists():
        await run_in_threadpool(shutil.copyfile, src_path, target_path)
    else:
        raw = await run_in_threadpool(build_pptx_bytes, deck)
        await run_in_threadpool(target_path.write_bytes, raw)

    await db.execute(
        insert(classroom_resources).values(
            id=rid,
            class_id=body.class_id,
            uploader_id=user.id,
            title=row['title'],
            description=deck.get('subtitle', 'AI 智能编撰教学与任务课件'),
            kind='ai_ppt',
            filename=filename,
            storage_path=str(target_path),
            mime_type='application/vnd.openxmlformats-officedocument.presentationml.presentation',
            preview_payload={
                'format': 'slides',
                'slide_count': len(deck.get('slides', [])),
                'slides': deck.get('slides', []),
            },
        )
    )
    await db.execute(
        update(teacher_ai_ppts).where(teacher_ai_ppts.c.id == ppt_id).values(status='adopted')
    )

    pack_id = None
    if body.mode == 'add_to_task_pack':
        courseware_item = {
            'id': f'item_ppt_{uuid4().hex[:8]}',
            'kind': 'courseware',
            'title': f"阅览课件：{row['title']}",
            'subtitle': f"共 {len(deck.get('slides', []))} 页专题幻灯片（支持站内直接放映阅览）",
            'target_route': f'/classes?classId={body.class_id}&resourceId={rid}',
            'external_url': '',
            'ref_id': rid,
            'meta': {'resource_id': rid},
        }

        if body.existing_pack_id:
            existing_pack = (
                await db.execute(
                    select(classroom_task_packs).where(
                        classroom_task_packs.c.id == body.existing_pack_id,
                        classroom_task_packs.c.class_id == body.class_id,
                    )
                )
            ).mappings().first()
            if existing_pack:
                updated_items = list(existing_pack['items'] or []) + [courseware_item]
                await db.execute(
                    update(classroom_task_packs)
                    .where(classroom_task_packs.c.id == body.existing_pack_id)
                    .values(items=updated_items)
                )
                pack_id = body.existing_pack_id

        if not pack_id:
            pack_id = uuid4().hex
            pack_title = body.task_pack_title.strip() or f"{row['title']} · 配套教学任务包"
            items_to_add = [courseware_item]
            ctx = deck.get('context') or {}
            if ctx.get('crime_id') or ctx.get('chapter_id'):
                q_params = f"chapter={ctx.get('chapter_id', '')}"
                if ctx.get('crime_id'):
                    q_params += f"&crime={ctx['crime_id']}"
                items_to_add.append({
                    'id': f'item_crime_{uuid4().hex[:8]}',
                    'kind': 'crime_read',
                    'title': f"精读罪名：{ctx.get('crime_name') or ctx.get('chapter_title') or '关联罪名专题'}",
                    'subtitle': ctx.get('article_label', '阅读原文与核心构成要件'),
                    'target_route': f'/learn?{q_params}',
                    'external_url': '',
                    'ref_id': ctx.get('crime_id') or ctx.get('chapter_id', ''),
                    'meta': ctx,
                })
            if ctx.get('case_id'):
                items_to_add.append({
                    'id': f'item_case_{uuid4().hex[:8]}',
                    'kind': 'case_read',
                    'title': f"研读案例：{ctx.get('case_title') or '配套典型判例'}",
                    'subtitle': ctx.get('case_court', '案例资料库'),
                    'target_route': f"/cases?chapter={ctx.get('chapter_id', '')}&case={ctx['case_id']}",
                    'external_url': '',
                    'ref_id': ctx['case_id'],
                    'meta': ctx,
                })
            await db.execute(
                insert(classroom_task_packs).values(
                    id=pack_id,
                    class_id=body.class_id,
                    teacher_id=user.id,
                    title=pack_title,
                    description='由 AI 教学课件一键采用并生成的配套研习任务包。',
                    items=items_to_add,
                )
            )
            await db.execute(
                insert(classroom_messages).values(
                    id=uuid4().hex,
                    class_id=body.class_id,
                    sender_id=user.id,
                    recipient_id=None,
                    content=f'【新发布课件与教学任务包】教师已发布《{row["title"]}》及配套任务包《{pack_title}》，请前往查阅并完成研习。',
                    msg_type='pack_notice',
                )
            )
    else:
        await db.execute(
            insert(classroom_messages).values(
                id=uuid4().hex,
                class_id=body.class_id,
                sender_id=user.id,
                recipient_id=None,
                content=f'【新发布课堂资源】教师已向课堂推送课件《{row["title"]}》，可在「课堂资源总览」就地放映观看。',
                msg_type='resource_notice',
            )
        )

    return {
        'ok': True,
        'resource_id': rid,
        'task_pack_id': pack_id,
        'mode': body.mode,
    }
