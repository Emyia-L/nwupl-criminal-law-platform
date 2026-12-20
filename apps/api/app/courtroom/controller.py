"""Own the turn order, persistent state transitions and per-role checkpoints."""

from uuid import uuid4
from contracts.models import Accepted
from ..errors import ApiFailure
from ..interaction.service import SessionService
from ..storage.models import (
    CourtPackRecord,
    InteractionSession,
    TrialSessionRecord,
    TrialEventRecord,
    TrialCheckpointRecord,
    RoleSnapshotRecord,
)
from .packs import pack


class Court(SessionService):
    channel_kind = "trial"

    async def _owned(self, db, id, user, lock=False):
        row = await super()._owned(db, id, user, lock)
        if row.kind != "trial" or (row.state.get("preview") and not user.teacher):
            raise ApiFailure("NOT_FOUND", 404, "庭审不可访问。")
        return row

    def _accepted(self, row):
        return Accepted(
            session_id=row.id,
            status=row.status,
            revision=row.revision,
            events_url=f"/api/v1/trials/{row.id}/events",
        )

    def position(self, row, domain):
        d = row.state
        if d["index"] == len(d["turns"]):
            domain.stage, domain.speaker, row.status = "finished", None, "completed"
        else:
            domain.stage, domain.speaker = d["turns"][d["index"]]
            row.status = "waiting_input" if row.student_role == domain.speaker else "running"
        row.pending_questions = (
            [{"id": "seat", "prompt": "请当前席位发言。"}] if row.status == "waiting_input" else []
        )
        domain.status = row.status

    async def create(self, db, user, key, body):
        payload = body.model_dump(mode="json")
        replay = await self._replay(db, user, "court.start", key, payload)
        if replay:
            return replay
        if body.package.id.startswith("pack."):
            frozen = await db.get(CourtPackRecord, body.package.id)
            if (
                not frozen
                or body.package.version != 1
                or frozen.owner_id != user.id
                or (frozen.payload["preview"] and not user.teacher)
            ):
                raise ApiFailure("NOT_FOUND", 404, "冻结包不可访问。")
            if body.selected_material_ids or body.analysis_revision or body.fact_ids:
                raise ApiFailure("INVALID_STATE", 409, "修改材料需重新生成训练包。")
            d = dict(frozen.payload, engine=body.engine)
        else:
            d = await pack(db, user, body)
            d["template"] = d["package"]
        id = uuid4()
        role = None if body.mode == "observe" else body.mode.removeprefix("student_")
        domain = TrialSessionRecord(
            id=id,
            owner_id=user.id,
            mode=body.mode,
            student_role=role,
            package_id=d["template"]["id"],
            package_version=d["template"]["version"],
            manifest={k: d[k] for k in ("case", "package", "analysis_revision", "materials")},
            revision=1,
            generation=1,
        )
        db.add(domain)
        await db.flush()
        row = InteractionSession(
            id=id,
            trial_id=id,
            owner_id=user.id,
            kind="trial",
            label=d["title"],
            student_role=role,
            revision=1,
            generation=1,
            next_sequence=1,
            state=d,
        )
        self.position(row, domain)
        db.add(row)
        await db.flush()
        self.append_event(db, row, "status.changed", "已冻结庭审材料。")
        return self._command(db, row, user, "court.start", key, payload)

    async def apply(self, db, user, row, body, key, utterance):
        domain = await db.get(TrialSessionRecord, row.id)
        d = dict(row.state)
        op = body.operation
        if op in ("step", "speak"):
            manual = op == "speak"
            if manual and (
                row.status != "waiting_input" or body.role != domain.speaker or body.role != row.student_role
            ):
                raise ApiFailure("FORBIDDEN", 403, "当前席位无发言权。")
            if not manual and row.status != "running":
                raise ApiFailure("INVALID_STATE", 409, "当前须等待席位输入或恢复。")
            if manual and (
                not body.text.strip() or (body.material_id and body.material_id not in d["materials"])
            ):
                raise ApiFailure("VALIDATION_ERROR", 422, "需要发言正文及有效的公开材料编号。")
            if manual and (
                body.action not in d["actions"][domain.stage]
                or (body.action == "present_material" and not body.material_id)
            ):
                raise ApiFailure("INVALID_STATE", 409, "本阶段不允许该动作或缺少展示材料。")
            line = (
                utterance
                if not manual
                else dict(
                    text=body.text.strip(),
                    material_id=body.material_id,
                    focus="学生主张",
                    action=body.action,
                    issue=body.issue,
                )
            )
            line = dict(**line, role=domain.speaker, stage=domain.stage, turn=d["index"] + 1)
            event = TrialEventRecord(
                id=uuid4(),
                session_id=row.id,
                sequence=line["turn"],
                revision=row.revision + 1,
                generation=row.generation,
                access_scope="public",
                actor_user_id=user.id if manual else None,
                payload=line,
            )
            db.add(event)
            await db.flush()
            memory = dict(d.get("memory", {}))
            memory[domain.speaker] = [
                *memory.get(domain.speaker, []),
                {k: line[k] for k in ("turn", "issue", "focus", "material_id", "action")},
            ]
            d.update(index=d["index"] + 1, history=[*d["history"], line], memory=memory)
            row.state = d
            self.position(row, domain)
            cp = TrialCheckpointRecord(
                id=uuid4(),
                session_id=row.id,
                last_event_id=event.id,
                controller_state=dict(
                    index=d["index"], stage=domain.stage, speaker=domain.speaker, status=row.status
                ),
            )
            db.add(cp)
            await db.flush()
            for role, card in d["cards"].items():
                db.add(
                    RoleSnapshotRecord(
                        checkpoint_id=cp.id,
                        role=role,
                        agent_state=dict(
                            card=card,
                            memory=memory.get(role, []),
                            own_turns=[h["turn"] for h in d["history"] if h["role"] == role],
                            public_through=line["turn"],
                        ),
                    )
                )
        elif op == "pause" and row.status in ("waiting_input", "running"):
            row.status = "paused"
        elif op == "continue" and row.status == "paused":
            self.position(row, domain)
        elif op == "cancel" and row.status not in ("completed", "cancelled"):
            row.status = "cancelled"
        elif op == "local" and row.status == "running":
            row.state = {**d, "engine": "local"}
        else:
            raise ApiFailure("INVALID_STATE", 409, "当前状态不支持该操作。")
        row.revision += 1
        row.generation += 1
        domain.status, domain.revision, domain.generation = row.status, row.revision, row.generation
        self.append_event(
            db, row, "run.completed" if row.status == "completed" else "status.changed", "庭审状态已更新。"
        )
        return self._command(db, row, user, "court." + str(row.id), key, body.model_dump(mode="json"))
