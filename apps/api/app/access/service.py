from uuid import UUID

from sqlalchemy import select
from contracts.models import TeachingCase, TrialPackage, RoleCard, VersionRef, Material
from contracts.api import CasesView, TrialPackageView, ContentList, ContentView, ContentDetail
from contracts.access import IdentityView, TrialMaterialsView
from ..auth import resolve_user, require_teacher, may_read
from ..errors import ApiFailure
from ..storage.models import ContentVersion, TrialSessionRecord, CourtPackRecord, InteractionSession

MANAGED_KINDS = {'crime', 'knowledge_point', 'source', 'case', 'teacher_guide', 'trial_package', 'rubric'}
TITLES = {'teacher_guide': '教师参考', 'trial_package': '训练包', 'rubric': '评分量表'}


class AccessService:
    def __init__(self, database):
        self.database = database

    async def identity(self, user_id):
        async with self.database.transaction() as session:
            user = await resolve_user(session, user_id)
            permissions = ['case.read_published', 'trial.read_own', 'interaction.own']
            if user.teacher:
                permissions += ['content.preview', 'content.teacher_private']
            return IdentityView(id=user.id, display_name=user.display_name, role=user.role,
                auth_version=user.auth_version, permissions=permissions)

    @staticmethod
    def _consistent(row, model):
        value = model.model_validate(row.payload)
        if hasattr(value, 'ref') and (value.ref.id != row.id or value.ref.version != row.version):
            raise ApiFailure('INTERNAL_ERROR', 500, '资料版本不一致，请联系教师。')
        if hasattr(value, 'review') and value.review.status != row.status:
            raise ApiFailure('INTERNAL_ERROR', 500, '资料审核状态不一致，请联系教师。')
        return value

    async def cases(self, user_id):
        async with self.database.transaction() as session:
            await resolve_user(session, user_id)
            rows = (await session.scalars(select(ContentVersion).where(ContentVersion.kind == 'case',
                ContentVersion.status == 'published', ContentVersion.access_scope == 'public').order_by(ContentVersion.id, ContentVersion.version))).all()
            return CasesView(items=[self._consistent(row, TeachingCase) for row in rows])

    async def case(self, user_id, id, version):
        async with self.database.transaction() as session:
            await resolve_user(session, user_id)
            row = await session.get(ContentVersion, ('case', id, version))
            if row is None or row.status != 'published' or row.access_scope != 'public':
                raise ApiFailure('NOT_FOUND', 404, '资料不存在或尚未发布。')
            return self._consistent(row, TeachingCase)

    async def package(self, user_id, id, version):
        async with self.database.transaction() as session:
            user=await resolve_user(session, user_id)
            if id.startswith('pack.'):
                record=await session.get(CourtPackRecord,id)
                if not record or version!=1 or record.owner_id!=user.id or (record.payload['preview'] and not user.teacher):
                    raise ApiFailure('NOT_FOUND',404,'冻结训练包不可访问。')
                d=record.payload
                return TrialPackageView(package=d['package'],case=d['case'],review_status='draft',public_material_ids=list(d['materials']))
            row = await session.get(ContentVersion, ('trial_package', id, version))
            if row is None or row.status != 'published' or row.access_scope != 'public':
                raise ApiFailure('NOT_FOUND', 404, '训练包不存在或尚未发布。')
            package = self._consistent(row, TrialPackage)
            return TrialPackageView(package=package.ref, case=package.case, review_status=row.status,
                public_material_ids=package.public_material_ids)

    async def teacher_list(self, user_id):
        async with self.database.transaction() as session:
            user = await resolve_user(session, user_id)
            require_teacher(user)
            rows = (await session.scalars(select(ContentVersion).where(ContentVersion.kind.in_(MANAGED_KINDS),
                ContentVersion.access_scope.in_(['public', 'teacher_private'])).order_by(ContentVersion.kind, ContentVersion.id, ContentVersion.version))).all()
            return ContentList(items=[ContentView(ref=VersionRef(id=r.id, version=r.version), status=r.status,
                kind=r.kind, title=r.payload.get('title') or r.payload.get('name') or f'{r.id} · {TITLES.get(r.kind, r.kind)}') for r in rows])

    async def teacher_detail(self, user_id, id, version=None, kind=None):
        async with self.database.transaction() as session:
            user = await resolve_user(session, user_id)
            require_teacher(user)
            query = select(ContentVersion).where(ContentVersion.id == id,
                ContentVersion.kind.in_(MANAGED_KINDS), ContentVersion.access_scope.in_(['public', 'teacher_private']))
            if version is not None: query = query.where(ContentVersion.version == version)
            if kind is not None: query = query.where(ContentVersion.kind == kind)
            rows = (await session.scalars(query.order_by(ContentVersion.version.desc()))).all()
            if not rows:
                raise ApiFailure('NOT_FOUND', 404, '资料不存在或不在当前教师预览范围。')
            if len({r.kind for r in rows}) != 1:
                raise ApiFailure('VALIDATION_ERROR', 422, '请指定资料类型。')
            row = rows[0]
            if not may_read(user, row.access_scope, row.owner_role):
                raise ApiFailure('FORBIDDEN', 403, '无权读取此资料。')
            detail = ContentDetail.model_validate({'content': row.payload})
            value = detail.content
            expected_id = value.ref.id if hasattr(value, 'ref') else value.case.id + '.guide'
            expected_version = value.ref.version if hasattr(value, 'ref') else value.case.version
            if expected_id != row.id or expected_version != row.version or value.review.status != row.status:
                raise ApiFailure('INTERNAL_ERROR', 500, '资料版本或审核状态不一致。')
            return detail

    async def trial_materials(self, user_id, id: UUID):
        async with self.database.transaction() as session:
            user = await resolve_user(session, user_id)
            trial = await session.scalar(select(TrialSessionRecord).where(TrialSessionRecord.id == id,
                TrialSessionRecord.owner_id == user.id))
            if trial is None:
                raise ApiFailure('NOT_FOUND', 404, '训练不存在或无权访问。')
            if 'materials' in trial.manifest:
                channel=await session.get(InteractionSession,id)
                if not channel or (channel.state['preview'] and not user.teacher):
                    raise ApiFailure('NOT_FOUND',404,'训练不可访问。')
                d=channel.state
                card=d['cards'].get(trial.student_role,{})
                public=[Material.model_validate(m) for m in d['material_rows']]
                return TrialMaterialsView(trial_id=id,case=d['case'],role=trial.student_role,public_materials=public,
                    role_materials=card.get('private_materials',[]),role_instructions=card.get('instructions'))
            package_row = await session.get(ContentVersion, ('trial_package', trial.package_id, trial.package_version))
            if package_row is None or package_row.status not in {'published', 'archived'}:
                raise ApiFailure('NOT_FOUND', 404, '冻结的训练资料不可用。')
            package = self._consistent(package_row, TrialPackage)
            case_row = await session.get(ContentVersion, ('case', package.case.id, package.case.version))
            if case_row is None or case_row.status not in {'published', 'archived'}:
                raise ApiFailure('NOT_FOUND', 404, '冻结的案例资料不可用。')
            case = self._consistent(case_row, TeachingCase)
            allowed_ids = set(package.public_material_ids)
            if allowed_ids - {m.id for m in case.materials}:
                raise ApiFailure('INTERNAL_ERROR', 500, '训练材料引用不一致。')
            public = [m for m in case.materials if m.id in allowed_ids]
            role, private, instructions = trial.student_role, [], None
            expected_role = {'observe': None, 'student_prosecutor': 'prosecutor', 'student_defender': 'defender'}[trial.mode]
            if role != expected_role:
                raise ApiFailure('INTERNAL_ERROR', 500, '训练席位不一致。')
            if role:
                ref = package.role_card_refs[role]
                card_row = await session.get(ContentVersion, ('role_card', ref.id, ref.version))
                if card_row is None or card_row.status not in {'published', 'archived'} or card_row.access_scope != 'role_private' or card_row.owner_role != role:
                    raise ApiFailure('NOT_FOUND', 404, '当前席位材料不可用。')
                card = RoleCard.model_validate(card_row.payload)
                if card.case != case.ref or card.role != role:
                    raise ApiFailure('INTERNAL_ERROR', 500, '角色材料引用不一致。')
                private = [m for m in card.private_materials if may_read(user, m.visibility.scope, m.visibility.role, assigned_role=role)]
                instructions = card.instructions
            return TrialMaterialsView(trial_id=id, case=case.ref, role=role,
                public_materials=public, role_materials=private, role_instructions=instructions)

    async def trial_material(self, user_id, id, material_id):
        view = await self.trial_materials(user_id, id)
        for material in view.public_materials + view.role_materials:
            if material.id == material_id:
                return material
        raise ApiFailure('NOT_FOUND', 404, '材料不存在或不在当前席位范围。')
