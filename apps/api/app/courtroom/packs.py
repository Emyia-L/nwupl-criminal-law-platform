"""Build the public evidence and separate role cards from authorized versions."""

from hashlib import sha256
from sqlalchemy import select
from contracts.models import RoleCard, TeachingCase, TrialPackage
from ..errors import ApiFailure
from ..storage.models import AnalysisRevisionRecord, AnalysisSessionRecord, ContentVersion, InteractionSession
from .script import LINES


async def content(db, kind, ref, user):
    row = await db.get(ContentVersion, (kind, ref["id"], ref["version"]))
    if not row or (row.status != "published" and not user.teacher):
        raise ApiFailure("NOT_FOUND", 404, "材料版本不可访问。")
    return row


async def pack(db, user, body):
    row = await content(db, "trial_package", body.package.model_dump(), user)
    package = TrialPackage.model_validate(row.payload)
    if row.status != "published" and not body.reviewed_script:
        raise ApiFailure("VALIDATION_ERROR", 422, "教师预演前请核对阶段脚本。")
    case_row = await content(db, "case", package.case.model_dump(), user)
    case = TeachingCase.model_validate(case_row.payload)
    preview = any(r.status != "published" for r in (row, case_row))
    ids = body.selected_material_ids or package.public_material_ids
    if set(ids) - set(package.public_material_ids):
        raise ApiFailure("UNKNOWN_REFERENCE", 422, "材料不属于训练包。")
    materials = {m.id: m.text for m in case.materials if m.id in ids}
    material_rows = [m.model_dump(mode="json") for m in case.materials if m.id in ids]
    if set(ids) != materials.keys():
        raise ApiFailure("UNKNOWN_REFERENCE", 422, "缺少公开材料。")
    if body.analysis_revision:
        ref = body.analysis_revision
        report = await db.get(AnalysisRevisionRecord, (ref.id, ref.version))
        analysis = await db.get(AnalysisSessionRecord, report.session_id) if report else None
        if (
            not analysis
            or analysis.owner_id != user.id
            or (analysis.case_id, analysis.case_version) != (case.ref.id, case.ref.version)
        ):
            raise ApiFailure("NOT_FOUND", 404, "请选择本人对同一案例版本的报告。")
        interaction = await db.get(InteractionSession, analysis.id)
        if interaction.state.get("teacher_preview"):
            if not user.teacher:
                raise ApiFailure("NOT_FOUND", 404, "报告不可见。")
            preview = True
        facts = {f["id"]: f for f in report.payload["facts"]}
        if not body.fact_ids or set(body.fact_ids) - facts.keys():
            raise ApiFailure("UNKNOWN_REFERENCE", 422, "请选择报告中的事实。")
        for id in body.fact_ids:
            mid = "analysis." + (id if len(id) <= 90 else sha256(id.encode()).hexdigest())
            materials[mid] = facts[id]["status"] + " · " + facts[id]["text"]
            material_rows.append(
                dict(
                    id=mid,
                    title="分析事实 " + id + " · " + facts[id]["status"],
                    text=facts[id]["text"],
                    origin="user_supplied",
                    visibility={"scope": "public"},
                )
            )
    elif body.fact_ids:
        raise ApiFailure("VALIDATION_ERROR", 422, "须指定分析报告版本。")
    cards = {}
    for role, ref in package.role_card_refs.items():
        record = await content(db, "role_card", ref.model_dump(), user)
        card = RoleCard.model_validate(record.payload)
        if (
            card.case != case.ref
            or card.role != role
            or record.owner_role != role
            or record.access_scope != "role_private"
        ):
            raise ApiFailure("UNKNOWN_REFERENCE", 422, "角色卡与席位不匹配。")
        preview |= record.status != "published"
        cards[role] = card.model_dump(mode="json")
        if body.fact_ids or set(ids) != set(package.public_material_ids):
            cards[role]["instructions"] = (
                "仅依据本庭选定的公开材料履行" + role + "席位职责。区分原文、补充与假设，未知事项留待核对。"
            )
            cards[role]["private_materials"] = []
    turns = []
    for stage in package.stages:
        script = LINES.get(stage.stage, {})
        if (
            not script
            or set(script) - set(stage.allowed_roles)
            or len(script) > stage.max_turns
            or "speak" not in stage.allowed_actions
        ):
            raise ApiFailure("INVALID_STATE", 409, "阶段脚本与席位配置不匹配。")
        turns.extend([stage.stage, r] for r in script)
    rubrics = {}
    for seat in ('prosecutor','defender'):
        rid='RUBRIC.'+seat
        latest=await db.scalar(select(ContentVersion.version).where(ContentVersion.kind=='rubric', ContentVersion.id==rid, ContentVersion.status=='published').order_by(ContentVersion.version.desc()).limit(1))
        rubrics[seat]=dict(id=rid,version=latest or 1)
    return dict(
        rubrics=rubrics,
        title=case.title,
        case=package.case.model_dump(),
        package=package.ref.model_dump(),
        materials=materials,
        cards=cards,
        turns=turns,
        index=0,
        history=[],
        memory={r: [] for r in cards},
        engine=body.engine,
        preview=preview,
        material_rows=material_rows,
        role_refs={role: ref.model_dump() for role, ref in package.role_card_refs.items()},
        actions={s.stage.value: list(s.allowed_actions) for s in package.stages},
        analysis_revision=body.analysis_revision.model_dump() if body.analysis_revision else None,
    )
