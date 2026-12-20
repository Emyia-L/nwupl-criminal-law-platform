"""Owner-scoped export snapshots and teacher-authored content versions."""

from datetime import datetime, timezone
from io import BytesIO
import json, re
from uuid import uuid4, UUID
from hashlib import sha256
from fastapi import APIRouter, Request, Response
from sqlalchemy import select, text, func
from docx import Document
from docx.shared import Pt
from contracts.api import ExportRequest, ContentDraft, PublishRequest
from contracts.models import (
    Crime,
    KnowledgePoint,
    TeachingCase,
    TrialPackage,
    Rubric,
    LegalSource,
    RoleCard,
    TeacherGuide,
    Review,
)
from contracts.study import CoursePack
from .auth import DatabaseAccess, require_teacher
from .interaction.routes import CommandKey
from .errors import ApiFailure
from .storage.models import (
    ContentVersion,
    DeliveryReceipt,
    SourceSpanRecord,
    MaterialRecord,
    InteractionSession,
)
from .storage.seed import digest, SeedConflict
from .study.editions import import_course
from .review import replay, session_for

router = APIRouter(prefix="/api/v1", tags=["delivery"])
KINDS = {
    Crime: "crime",
    KnowledgePoint: "knowledge_point",
    TeachingCase: "case",
    TrialPackage: "trial_package",
    Rubric: "rubric",
    LegalSource: "source",
    RoleCard: "role_card",
    TeacherGuide: "teacher_guide",
}


def fail(msg):
    raise ApiFailure("VALIDATION_ERROR", 422, msg)


async def receipt(db, user, op, key, body):
    lock = int.from_bytes(sha256((user.id + op + key).encode()).digest()[:8], "big", signed=True)
    await db.execute(text("SELECT pg_advisory_xact_lock(:lock)"), dict(lock=lock))
    old = await db.scalar(
        select(DeliveryReceipt).where(
            DeliveryReceipt.owner_id == user.id, DeliveryReceipt.operation == op, DeliveryReceipt.key == key
        )
    )
    stamp = digest(body.model_dump(mode="json"))
    if old and old.digest != stamp:
        raise ApiFailure("IDEMPOTENCY_CONFLICT", 409, "提交标识已用于其他内容。")
    return old, dict(id=uuid4(), owner_id=user.id, operation=op, key=key, digest=stamp)


class Export(ExportRequest):
    version: int | None = None


@router.post("/exports", status_code=202)
async def export(body: Export, request: Request, key: CommandKey, access: DatabaseAccess):
    db, user = access
    if body.kind == "analysis":
        v = await request.app.state.analysis_service.snapshot_analysis(user.id, body.session_id, body.version)
        if not v.result:
            fail("请先完成分析。")
        data = dict(
            title=v.title,
            report=v.result.model_dump(mode="json"),
            materials=[m.model_dump() for m in v.materials],
        )
    else:
        row = await session_for(db, user, body.session_id, body.kind == "review")
        if row.status != "completed":
            fail("请先完成庭审。")
        v = await replay(body.session_id, access)
        data = {k: v[k] for k in ("title", "role", "case", "materials", "events")}
        data["package"] = row.state["package"]
        if body.kind == "review":
            data.update(evaluations=v["evaluations"], comparison=v["comparison"])
    old, fields = await receipt(db, user, "export", key, body)
    if not old:
        db.add(
            DeliveryReceipt(
                **fields,
                payload=dict(
                    kind=body.kind,
                    format=body.format,
                    session=str(body.session_id),
                    teacher_payload=body.kind == "review" and user.teacher,
                    data=data,
                ),
            )
        )
    id = old.id if old else fields["id"]
    return dict(export_id=id, status="ready", download_url=f"/api/v1/exports/{id}/download")


async def exported(db, user, id):
    row = await db.get(DeliveryReceipt, id)
    if not row or row.owner_id != user.id or row.operation != "export":
        raise ApiFailure("NOT_FOUND", 404, "导出不存在。")
    d = row.payload
    if (
        not user.teacher
        and d["kind"] == "review"
        and (
            d.get("teacher_payload")
            or any("anchors" in c for a in d["data"].get("evaluations", []) for c in a["criteria"])
        )
    ):
        raise ApiFailure("NOT_FOUND", 404, "教师导出文件不可访问。")
    if d["kind"] == "analysis":
        session = await db.get(InteractionSession, UUID(d["session"]))
        if not session or (session.state.get("teacher_preview") and not user.teacher):
            raise ApiFailure("NOT_FOUND", 404, "导出不可见。")
    else:
        await session_for(db, user, UUID(d["session"]), d["kind"] == "review")
    return d


@router.get("/exports/{id}")
async def export_status(id: UUID, access: DatabaseAccess):
    await exported(*access, id)
    return dict(export_id=id, status="ready", download_url=f"/api/v1/exports/{id}/download")


def typeset(doc, data, kind):
    from docx.oxml.ns import qn

    doc.styles["Normal"]._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "微软雅黑")
    roles = {"judge": "法官", "defender": "辩方", "prosecutor": "控方", "witness": "证人"}

    def version(ref):
        return str(ref["id"]) + " · v" + str(ref["version"])

    def section(title, lines):
        doc.add_heading(title, 2)
        for line in lines:
            doc.add_paragraph(str(line))

    doc.add_heading(data["title"], 0)
    if kind == "analysis":
        report = data["report"]
        doc.add_paragraph("案例分析报告 · " + version(report["ref"]) + " · " + report["model_name"])
        section(
            "已核对的事实",
            [f"{f['id']}　{f['text']}　〔{', '.join(f['material_ids'])}〕" for f in report["facts"]],
        )
        for p in report["candidates"]:
            doc.add_heading("候选路径 " + p["crime_id"], 1)
            doc.add_paragraph(p["conclusion"])
            for e in p["elements"] + report["general_issues"]:
                section(
                    e["name"],
                    [
                        e["explanation"],
                        "关联事实　" + "、".join(e["fact_ids"]),
                        *[c["span_id"] + "　" + (c["quoted_text"] or "") for c in e["citations"]],
                    ],
                )
            section("反向因素", p["counterarguments"])
        section("待核实事项", report["unresolved"])
        section("结论限制", report["limits"])
        section("修订说明", [report["reason"], *report["changes"]])
        section(
            "依据版本",
            [
                version(b["span"]["source"])
                + "　"
                + b["entry"]["title"]
                + "　"
                + b["span"]["locator"]
                + "　"
                + "　".join(filter(None, [b["entry"].get("provenance"), *b["span"].get("urls", [])]))
                for b in report["evidence"]
            ],
        )
        section("材料原文", [m["title"] + "　" + m["locator"] + "　" + m["text"] for m in data["materials"]])
    else:
        doc.add_paragraph(
            "案例 "
            + version(data["case"])
            + "　训练包 "
            + version(data["package"])
            + "　"
            + roles.get(data["role"], "旁观模式")
        )
        section("公开材料", [k + "　" + s for k, s in data["materials"].items()])
        turns = {e["id"]: e["turn"] for e in data["events"]}
        section(
            "庭审笔录",
            [
                f"第{e['turn']}轮　{roles.get(e['role'], e['role'])}　{e['issue']}\n{e['text']}　〔{e['material_id'] or '未引用材料'}〕"
                for e in data["events"]
            ],
        )
        for a in data.get("evaluations", []):
            doc.add_heading(a["engine"] + "　" + version(a["rubric"]), 1)
            doc.add_paragraph(
                f"总分　{a['total'] if a['total'] is not None else '未观察'}　观察覆盖率　{a['coverage']:.0%}"
            )
            doc.add_paragraph(a["reason"])
            for c, i in (
                (c, next(i for i in a["items"] if i["criterion_id"] == c["id"])) for c in a["criteria"]
            ):
                section(
                    c["title"] + "　" + (str(i["level"]) + "级" if i["observed"] else "未观察"),
                    [
                        i["reason"],
                        i["improvement"],
                        "证据　" + "、".join(f"第{turns[k]}轮" for k in i["event_ids"]),
                    ],
                )
        if data.get("comparison"):
            section(
                "重练前后",
                [
                    f"原训练 {data['comparison']['before']}　重练 {data['comparison']['after']}　原庭审 {data['comparison']['parent']}"
                ],
            )


@router.get("/exports/{id}/download")
async def download(id: UUID, access: DatabaseAccess):
    d = await exported(*access, id)
    if d["format"] == "json":
        raw = json.dumps(d["data"], indent=2, ensure_ascii=False).encode()
        mime = "application/json"
    else:
        doc = Document()
        doc.styles["Normal"].font.name = "Microsoft YaHei"
        doc.styles["Normal"].font.size = Pt(11)
        # XML 1.0 excludes control characters found in some pasted material.
        clean = json.loads(json.dumps(d["data"], ensure_ascii=False))

        def safe(v):
            if isinstance(v, str):
                return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v)
            if isinstance(v, list):
                return list(map(safe, v))
            if isinstance(v, dict):
                return {safe(k): safe(x) for k, x in v.items()}
            return v

        typeset(doc, safe(clean), d["kind"])
        out = BytesIO()
        doc.save(out)
        raw = out.getvalue()
        mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return Response(
        raw,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{d["kind"]}-{id}.{d["format"]}"'},
    )


async def write(body, key, access, path_id=None):
    db, user = access
    require_teacher(user)
    c = body.content
    kind = KINDS[type(c)]
    id = (
        c.ref.id
        if hasattr(c, "ref")
        else c.case.id + "." + (c.role.value if isinstance(c, RoleCard) else "guide")
    )
    if path_id and path_id != id:
        fail("路径与资料编号不符。")
    old, fields = await receipt(db, user, "edit", key, body)
    if old:
        return old.payload
    await db.execute(text("SELECT pg_advisory_xact_lock(336471133260)"))
    current = (
        await db.scalar(
            select(func.max(ContentVersion.version)).where(
                ContentVersion.kind == kind, ContentVersion.id == id
            )
        )
        or 0
    )
    if current != body.expected_version:
        raise ApiFailure("VERSION_CONFLICT", 409, "资料已出现较新版本。")
    version = current + 1
    data = c.model_dump(mode="json")
    ref = dict(id=id, version=version)
    if "ref" in data:
        data["ref"] = ref
    if "review" in data:
        data["review"] = Review(status="draft").model_dump(mode="json")
    if isinstance(c, LegalSource):
        for n, s in enumerate(data["spans"], 1):
            s.update(id=f"{id}.v{version}.s{n}", source=ref)
    c = type(c).model_validate(data)
    scope = (
        "role_private"
        if kind == "role_card"
        else "teacher_private"
        if kind in ("teacher_guide", "rubric")
        else "public"
    )
    row = ContentVersion(
        kind=kind,
        id=id,
        version=version,
        status="draft",
        access_scope=scope,
        owner_role=c.role if kind == "role_card" else None,
        payload=data,
        checksum=digest(data),
    )
    db.add(row)
    await db.flush()
    if kind == "source":
        for s in c.spans:
            db.add(
                SourceSpanRecord(
                    id=s.id, source_id=id, source_version=version, locator=s.locator, text=s.text, page=s.page
                )
            )
    if kind in ("case", "role_card"):
        case_ref = ref if kind == "case" else data["case"]
        if kind == "role_card" and not await db.get(
            ContentVersion, ("case", case_ref["id"], case_ref["version"])
        ):
            fail("角色卡的案例版本不存在。")
        for m in c.materials if kind == "case" else c.private_materials:
            db.add(
                MaterialRecord(
                    owner_kind=kind,
                    owner_id=id,
                    owner_version=version,
                    id=m.id,
                    case_id=case_ref["id"],
                    case_version=case_ref["version"],
                    access_scope=scope,
                    owner_role=row.owner_role,
                    payload=m.model_dump(mode="json"),
                )
            )
    result = dict(ref=ref, status="draft", kind=kind)
    db.add(DeliveryReceipt(**fields, payload=result))
    return result


@router.post("/admin/content", status_code=201)
async def create(body: ContentDraft, key: CommandKey, access: DatabaseAccess):
    return await write(body, key, access)


@router.put("/admin/content/{id}")
async def edit(id: str, body: ContentDraft, key: CommandKey, access: DatabaseAccess):
    return await write(body, key, access, id)


@router.post("/admin/content/{id}/publish")
async def publish(id: str, kind: str, body: PublishRequest, key: CommandKey, access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    if kind not in KINDS.values():
        fail("资料类型不存在。")
    old, fields = await receipt(db, user, "pub." + kind + "." + id, key, body)
    if old:
        return old.payload
    row = await db.get(ContentVersion, (kind, id, body.expected_version), with_for_update=True)
    if not row:
        fail("资料版本不存在。")
    if row.status not in ("draft", "pending_review"):
        raise ApiFailure("INVALID_STATE", 409, "该版本已经发布或归档。")
    d = dict(row.payload)
    refs = []
    if kind == "trial_package":
        refs = [
            ("case", d["case"]),
            *[("role_card", r) for r in d["role_card_refs"].values()],
            *[("source", r) for r in d["source_refs"]],
        ]
        case = await db.get(ContentVersion, ("case", d["case"]["id"], d["case"]["version"]))
        if not case or set(d["public_material_ids"]) - {m["id"] for m in case.payload["materials"]}:
            fail("训练包引用了缺失材料。")
        for seat, ref in d["role_card_refs"].items():
            card = await db.get(ContentVersion, ("role_card", ref["id"], ref["version"]))
            if not card or card.payload.get("case") != d["case"] or card.owner_role != seat or card.payload.get("role") != seat:
                fail("角色卡与训练包的案例版本或席位不匹配。")
    if kind in ("crime", "knowledge_point"):
        refs.extend(("source", r) for r in d.get("source_refs", []))
    for typ, ref in refs:
        dep = await db.get(ContentVersion, (typ, ref["id"], ref["version"]))
        if not dep or dep.status != "published":
            fail("请先审核发布依赖的 " + ref["id"])
    if "review" in d:
        d["review"] = Review(
            status="published", reviewer_id=user.id, reviewed_at=datetime.now(timezone.utc)
        ).model_dump(mode="json")
    row.status = "published"
    row.payload = d
    row.checksum = digest(d)
    result = dict(
        kind=kind, ref=dict(id=id, version=row.version), status="published", review_note=body.review_note
    )
    db.add(DeliveryReceipt(**fields, payload=result))
    return result


@router.post("/admin/course-editions", status_code=201)
async def course(body: CoursePack, access: DatabaseAccess):
    db, user = access
    require_teacher(user)
    try:
        result = await db.run_sync(lambda session: import_course(session, pack=body))
    except SeedConflict:
        fail("请核对课程版本、关联案例、罪名和法源片段。")
    return dict(version=body.version, status=result)
