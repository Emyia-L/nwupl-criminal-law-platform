"""Transactions own both session state and events; reading never executes a workflow."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import select, text

from contracts.api import VisibleEvent
from contracts.models import Accepted, AnalysisInput, ControlRequest
from contracts.interaction import InteractionView, ProbeCreate
from ..storage.models import InteractionSession, InteractionEvent, InteractionCommand, EventCursor
from ..storage.seed import digest
from ..errors import ApiFailure
from ..auth import resolve_user, may_read


QUESTIONS = [
    {'id': 'Q1', 'prompt': '请填写一段测试输入，用于验证保存与继续。'},
    {'id': 'Q2', 'prompt': '请补充一段测试输入，或选择“暂时无法补充”。'},
]
TERMINAL = {'completed', 'cancelled', 'failed'}


@dataclass(frozen=True)
class StreamPosition:
    position: int
    user_role: str
    access_version: int
    auth_version: int = 1


class SessionService:
    channel_kind = 'transport_probe'
    def __init__(self, database, settings):
        self.database, self.settings = database, settings

    async def _user(self, session, user_id):
        return await resolve_user(session, user_id)

    async def _owned(self, session, id, user, lock=False):
        query = select(InteractionSession).where(InteractionSession.id == id, InteractionSession.owner_id == user.id)
        if lock:
            query = query.with_for_update()
        row = await session.scalar(query)
        if row is None:
            raise ApiFailure('NOT_FOUND', 404, '会话不存在或无权访问。')
        return row

    async def _replay(self, session, user, operation, key, payload):
        # Same key serializes before replay/state checks; different keys serialize on the session row.
        lock = int.from_bytes(sha256(f'{user.id}\0{operation}\0{key}'.encode()).digest()[:8], 'big', signed=True)
        await session.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': lock})
        old = await session.scalar(select(InteractionCommand).where(InteractionCommand.user_id == user.id,
            InteractionCommand.operation == operation, InteractionCommand.key == key))
        if old:
            await self._owned(session, old.session_id, user)
            if old.request_digest != digest(payload):
                raise ApiFailure('IDEMPOTENCY_CONFLICT', 409, '此提交标识已用于不同内容。')
            return Accepted.model_validate(old.response_payload)
        return None

    def _accepted(self, row):
        return Accepted(session_id=row.id, status=row.status, revision=row.revision,
            events_url=f'/api/v1/dev/interaction-sessions/{row.id}/events')

    def _command(self, session, row, user, operation, key, payload):
        accepted = self._accepted(row)
        session.add(InteractionCommand(user_id=user.id, operation=operation, key=key,
            request_digest=digest(payload), request_payload=payload, session_id=row.id,
            response_payload=accepted.model_dump(mode='json')))
        return accepted

    def append_event(self, session, row, event, message, *, scope='public', role=None):
        # An allowlisted DTO prevents arbitrary state/private payloads entering a stream projection.
        value = VisibleEvent(event_id=uuid4(), session_id=row.id, cursor='not-issued', event=event,
            revision=row.revision, message=message)
        payload = value.model_dump(mode='json', exclude={'event_id', 'session_id', 'cursor'})
        session.add(InteractionEvent(id=value.event_id, session_id=row.id, sequence=row.next_sequence,
            access_scope=scope, owner_role=role, payload=payload))
        row.next_sequence += 1

    async def create_probe(self, user_id, key, body: ProbeCreate):
        payload = body.model_dump(mode='json')
        async with self.database.transaction() as session:
            user = await self._user(session, user_id)
            replay = await self._replay(session, user, 'create_probe', key, payload)
            if replay:
                return replay
            row = InteractionSession(id=uuid4(), owner_id=user.id, kind='transport_probe', label=body.label,
                status='waiting_input', revision=1, generation=0, access_version=1, next_sequence=1,
                pending_questions=[QUESTIONS[0]], state={'submissions': []})
            session.add(row)
            await session.flush()
            self.append_event(session, row, 'status.changed', '通信自检会话已创建。')
            self.append_event(session, row, 'input.required', QUESTIONS[0]['prompt'])
            return self._command(session, row, user, 'create_probe', key, payload)

    async def submit_input(self, user_id, id, key, body: AnalysisInput):
        payload = body.model_dump(mode='json')
        operation = f'{id}:input'
        async with self.database.transaction() as session:
            user = await self._user(session, user_id)
            replay = await self._replay(session, user, operation, key, payload)
            if replay:
                return replay
            row = await self._owned(session, id, user, lock=True)
            self._revision(row, body.expected_revision)
            if row.kind != 'transport_probe' or row.status != 'waiting_input':
                raise ApiFailure('INVALID_STATE', 409, '当前会话不接受测试输入。')
            pending = {question['id'] for question in row.pending_questions}
            supplied = set(body.answers) | set(body.cannot_answer)
            if supplied != pending or len(body.cannot_answer) != len(set(body.cannot_answer)):
                raise ApiFailure('UNKNOWN_REFERENCE', 422, '请回答当前待答问题，或明确选择暂时无法补充。')
            submissions = list(row.state['submissions']) + [dict(question_id=q, answer=body.answers.get(q),
                cannot_answer=q in body.cannot_answer) for q in sorted(pending)]
            row.state = {'submissions': submissions}
            row.revision += 1
            next_index = len(submissions)
            row.pending_questions = QUESTIONS[next_index:next_index+1]
            row.status = 'waiting_input' if row.pending_questions else 'completed'
            self.append_event(session, row, 'status.changed', '本次测试输入已保存。')
            if row.pending_questions:
                self.append_event(session, row, 'input.required', row.pending_questions[0]['prompt'])
            else:
                self.append_event(session, row, 'run.completed', '会话通信自检已完成，输入与事件已保存。')
            return self._command(session, row, user, operation, key, payload)

    @staticmethod
    def _revision(row, expected):
        if row.revision != expected:
            raise ApiFailure('VERSION_CONFLICT', 409, '会话已更新，请刷新后再提交。')

    async def control_probe(self, user_id, id, key, body: ControlRequest):
        payload = body.model_dump(mode='json')
        operation = f'{id}:control'
        async with self.database.transaction() as session:
            user = await self._user(session, user_id)
            replay = await self._replay(session, user, operation, key, payload)
            if replay:
                return replay
            row = await self._owned(session, id, user, lock=True)
            self._revision(row, body.expected_revision)
            if row.kind != 'transport_probe':
                raise ApiFailure('INVALID_STATE', 409, '此接口仅控制通信自检会话。')
            if body.operation == 'pause' and row.status == 'waiting_input':
                row.status = 'paused'
            elif body.operation == 'continue' and row.status == 'paused':
                row.status = 'waiting_input'
            elif body.operation == 'cancel' and row.status not in TERMINAL:
                row.status = 'cancelled'
                row.pending_questions = []
            else:
                raise ApiFailure('INVALID_STATE', 409, '当前状态不允许此操作。')
            row.revision += 1
            row.generation += 1
            self.append_event(session, row, 'status.changed', {'paused': '会话已暂停，待答问题仍保留。',
                'waiting_input': '会话已继续，请回答保留的问题。', 'cancelled': '会话已取消。'}[row.status])
            if row.status == 'waiting_input':
                self.append_event(session, row, 'input.required', row.pending_questions[0]['prompt'])
            return self._command(session, row, user, operation, key, payload)

    def _cursor(self, session, row, user, position):
        id = uuid4()
        session.add(EventCursor(id=id, session_id=row.id, user_id=user.id, user_role=user.role,
            auth_version=user.auth_version, access_version=row.access_version, position=position,
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=self.settings.event_cursor_ttl_seconds)))
        return str(id)

    @staticmethod
    def _visible(event, row, user):
        return may_read(user, event.access_scope, event.owner_role, assigned_role=row.student_role)

    def _project(self, session, events, row, user):
        return [VisibleEvent(event_id=e.id, session_id=row.id,
            cursor=self._cursor(session, row, user, e.sequence), **e.payload)
            for e in events if self._visible(e, row, user)]

    async def snapshot(self, user_id, id):
        async with self.database.transaction() as session:
            user = await self._user(session, user_id)
            # A row lock gives state, history and snapshot cursor one committed boundary.
            row = await self._owned(session, id, user, lock=True)
            if row.kind != 'transport_probe':
                raise ApiFailure('NOT_FOUND', 404, '此自检接口不返回业务会话。')
            events = (await session.scalars(select(InteractionEvent).where(
                InteractionEvent.session_id == id).order_by(InteractionEvent.sequence))).all()
            return InteractionView(session_id=id, kind=row.kind, label=row.label, status=row.status,
                revision=row.revision, generation=row.generation, pending_questions=row.pending_questions,
                submissions=row.state['submissions'], history=self._project(session, events, row, user),
                cursor=self._cursor(session, row, user, row.next_sequence-1), events_url=self._accepted(row).events_url)

    async def open_stream(self, user_id, id, token):
        async with self.database.transaction() as session:
            user = await self._user(session, user_id)
            row = await self._owned(session, id, user)
            if row.kind != self.channel_kind:
                raise ApiFailure('NOT_FOUND', 404, '此自检接口不返回业务会话。')
            position = 0
            if token:
                try:
                    cursor = await session.get(EventCursor, UUID(token))
                except ValueError:
                    cursor = None
                if cursor is None or cursor.session_id != id or cursor.user_id != user.id or cursor.user_role != user.role or cursor.auth_version != user.auth_version or cursor.access_version != row.access_version or cursor.expires_at <= datetime.now(timezone.utc):
                    raise ApiFailure('EVENT_CURSOR_EXPIRED', 410, '事件游标无效或已过期，请重新获取会话快照。')
                position = cursor.position
            return StreamPosition(position, user.role, row.access_version, user.auth_version)

    async def read_events(self, user_id, id, position: StreamPosition):
        async with self.database.transaction() as session:
            user = await self._user(session, user_id)
            row = await self._owned(session, id, user, lock=True)
            if user.role != position.user_role or user.auth_version != position.auth_version or row.access_version != position.access_version:
                raise ApiFailure('EVENT_CURSOR_EXPIRED', 410, '会话访问范围已更新，请重新获取快照。')
            events = (await session.scalars(select(InteractionEvent).where(
                InteractionEvent.session_id == id, InteractionEvent.sequence > position.position).order_by(InteractionEvent.sequence))).all()
            visible = self._project(session, events, row, user)
            next_position = StreamPosition(row.next_sequence-1, user.role, row.access_version, user.auth_version)
            return visible, next_position, row.status in TERMINAL

    async def commit_worker_result(self, id, expected_revision, generation, message):
        """Internal publication guard, for future workers. Never exposed as a client command."""
        async with self.database.transaction() as session:
            row = await session.scalar(select(InteractionSession).where(InteractionSession.id == id).with_for_update())
            if row is None or row.revision != expected_revision or row.generation != generation or row.status != 'running':
                return False
            row.revision += 1
            row.status = 'completed'
            row.pending_questions = []
            self.append_event(session, row, 'run.completed', message)
            return True
