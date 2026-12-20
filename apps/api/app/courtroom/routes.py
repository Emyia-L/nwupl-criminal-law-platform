"""Courtroom commands and viewer-scoped read models."""

from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4
from fastapi import APIRouter, Request
from pydantic import Field
from sqlalchemy import select, text
from contracts.api import TrialPackageView
from contracts.courtroom import CourtStart, PrepareCourtPack
from contracts.models import Contract, Id, Accepted, StudentAction, ControlRequest
from ..auth import DatabaseAccess, AuthenticatedUserId
from ..errors import ApiFailure
from ..interaction.routes import CommandKey, stream_events
from ..storage.models import CourtPackRecord, ContentVersion, InteractionSession, TrialSessionRecord
from ..storage.seed import digest
from .agents import speech
from .controller import Court
from .packs import pack

router = APIRouter(prefix="/api/v1", tags=["courtroom"])


class Command(Contract):
    expected_revision: int
    operation: Literal["step", "speak", "pause", "continue", "cancel", "local"]
    text: str = Field(default="", max_length=4000)
    material_id: Id | None = None
    role: Literal["prosecutor", "defender"] | None = None
    issue: Literal["财物控制", "取得原因", "证据证明力", "行为经过", "主观认识", "因果联系"] = "证据证明力"
    action: Literal["speak", "ask_witness", "present_material"] = "speak"
    generation: int | None = None


def service(request):
    return Court(request.app.state.database, request.app.state.settings)


@router.post("/trial-packages", response_model=TrialPackageView, status_code=201)
async def prepare(body: PrepareCourtPack, key: CommandKey, access: DatabaseAccess):
    db, user = access
    lock = int.from_bytes(sha256(f"court.pack:{user.id}:{key}".encode()).digest()[:8], "big", signed=True)
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), dict(k=lock))
    record = await db.scalar(
        select(CourtPackRecord).where(CourtPackRecord.owner_id == user.id, CourtPackRecord.key == key)
    )
    stamp = digest(body.model_dump(mode="json"))
    if record:
        if record.payload["preview"] and not user.teacher:
            raise ApiFailure("NOT_FOUND", 404, "材料不可访问。")
        if stamp != record.digest:
            raise ApiFailure("IDEMPOTENCY_CONFLICT", 409, "同一提交标识对应不同材料。")
        d = record.payload
    else:
        start = CourtStart(
            package=body.template, mode="observe", **body.model_dump(exclude={"template", "case"})
        )
        d = await pack(db, user, start)
        if d["case"] != body.case.model_dump():
            raise ApiFailure("UNKNOWN_REFERENCE", 422, "案例版本与脚本不匹配。")
        ident = "pack." + uuid4().hex
        d.update(template=d["package"], package=dict(id=ident, version=1))
        db.add(CourtPackRecord(id=ident, owner_id=user.id, key=key, digest=stamp, payload=d))
    return TrialPackageView(
        package=d["package"], case=d["case"], public_material_ids=list(d["materials"]), review_status="draft"
    )


@router.get("/court-packages")
async def packages(access: DatabaseAccess):
    db, user = access
    query = select(ContentVersion).where(ContentVersion.kind == "trial_package")
    if not user.teacher:
        query = query.where(ContentVersion.status == "published")
    return [
        dict(
            ref=r.payload["ref"],
            case=r.payload["case"],
            status=r.status,
            stages=r.payload["stages"],
            materials=r.payload["public_material_ids"],
        )
        for r in await db.scalars(query)
    ]


@router.post("/trials", status_code=202)
async def start(body: CourtStart, request: Request, key: CommandKey, access: DatabaseAccess):
    return await service(request).create(*access, key, body)


@router.get("/trials")
async def sessions(access: DatabaseAccess):
    db, user = access
    query = select(InteractionSession).where(
        InteractionSession.kind == "trial", InteractionSession.owner_id == user.id
    )
    if not user.teacher:
        query = query.where(InteractionSession.state["preview"].as_boolean().is_(False))
    return [
        dict(id=r.id, title=r.label, status=r.status)
        for r in await db.scalars(query.order_by(InteractionSession.created_at.desc()))
    ]


@router.get("/trials/{id}")
async def view(id: UUID, request: Request, access: DatabaseAccess):
    db, user = access
    row = await service(request)._owned(db, id, user)
    d = row.state
    domain = await db.get(TrialSessionRecord, id)
    return {
        **{
            k: d[k]
            for k in ("title", "case", "package", "materials", "history", "engine", "analysis_revision")
        },
        "session": dict(
            session_id=id,
            kind="trial",
            status=row.status,
            revision=row.revision,
            case=d["case"],
            stage=domain.stage,
            speaker=domain.speaker,
        ),
        "generation": row.generation,
        "mode": domain.mode,
        "public_material_ids": list(d["materials"]),
        "allowed_actions": [
            a for a in d["actions"].get(domain.stage, []) if a in ("speak", "present_material", "ask_witness")
        ]
        if row.status == "waiting_input"
        else [],
        "role": row.student_role,
        "seat": d["cards"].get(row.student_role),
        "status": row.status,
        "revision": row.revision,
        "turn": d["turns"][d["index"]] if d["index"] < len(d["turns"]) else None,
    }


@router.post("/trials/{id}/commands", status_code=202)
async def command(id: UUID, body: Command, request: Request, key: CommandKey, actor: AuthenticatedUserId):
    svc = service(request)
    payload = body.model_dump(mode="json")
    async with svc.database.transaction() as db:
        user = await svc._user(db, actor)
        replay = await svc._replay(db, user, "court." + str(id), key, payload)
        if replay:
            return replay
        row = await svc._owned(db, id, user)
        svc._revision(row, body.expected_revision)
        if body.generation is not None and body.generation != row.generation:
            raise ApiFailure("VERSION_CONFLICT", 409, "席位执行代次已变化。")
        d = row.state
        if body.operation == "step" and row.status != "running":
            raise ApiFailure("INVALID_STATE", 409, "当前不能代替席位发言。")
    line = await speech(request, actor, id, d) if body.operation == "step" else None
    async with svc.database.transaction() as db:
        user = await svc._user(db, actor)
        replay = await svc._replay(db, user, "court." + str(id), key, payload)
        if replay:
            return replay
        row = await svc._owned(db, id, user, lock=True)
        svc._revision(row, body.expected_revision)
        return await svc.apply(db, user, row, body, key, line)


@router.post("/trials/{id}/actions", status_code=202, response_model=Accepted)
async def student(id: UUID, body: StudentAction, request: Request, key: CommandKey, actor: AuthenticatedUserId):
    a = body.action
    if a.role not in ("prosecutor", "defender") or a.action not in (
        "speak",
        "present_material",
        "ask_witness",
    ):
        raise ApiFailure("FORBIDDEN", 403, "学生席位不能执行该动作。")
    if (
        a.span_ids
        or len(a.material_ids) > 1
        or a.reply_to_event_id
        or (a.target_role and a.action != "ask_witness")
    ):
        raise ApiFailure("UNKNOWN_REFERENCE", 422, "本次动作支持引用一项本庭公开材料。")
    return await command(
        id,
        Command(
            operation="speak",
            action=a.action,
            role=a.role,
            text=a.text,
            expected_revision=body.expected_revision,
            generation=body.generation,
            material_id=next(iter(a.material_ids), None),
        ),
        request,
        key,
        actor,
    )


@router.post("/trials/{id}/control", status_code=202, response_model=Accepted)
async def control(id: UUID, body: ControlRequest, request: Request, key: CommandKey, actor: AuthenticatedUserId):
    op = "step" if body.operation == "retry" else body.operation
    return await command(
        id, Command(operation=op, expected_revision=body.expected_revision), request, key, actor
    )


@router.get("/trials/{id}/events")
async def events(id: UUID, request: Request, user: AuthenticatedUserId):
    return await stream_events(service(request), id, request, user, request.headers.get("Last-Event-ID"))
