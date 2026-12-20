"""Resolve authenticated account sessions and enforce server-side role permissions."""
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from pydantic import TypeAdapter, ValidationError
from contracts.models import Id, Role, Visibility
from contracts.policy import Viewer, can_read
from .errors import ApiFailure
from .storage.models import User

from .accounts import session_identity

AuthenticatedUserId = Annotated[str, Depends(session_identity)]


@dataclass(frozen=True)
class Principal:
    id: str
    display_name: str
    role: str
    auth_version: int

    @property
    def teacher(self):
        return self.role == 'teacher'


async def resolve_user(session, user_id):
    try:
        id = TypeAdapter(Id).validate_python(user_id)
    except ValidationError:
        raise ApiFailure('UNAUTHENTICATED', 401, '请使用已启用的账号登录。') from None
    row = await session.get(User, id)
    if row is None or not row.active:
        raise ApiFailure('UNAUTHENTICATED', 401, '请使用已启用的账号登录。')
    return Principal(row.id, row.display_name, row.role, row.auth_version)


def require_teacher(user):
    if not user.teacher:
        raise ApiFailure('FORBIDDEN', 403, '此内容仅向授权教师开放。')


async def authorized(request: Request, identity: AuthenticatedUserId):
    async with request.app.state.database.transaction() as session:
        yield session, await resolve_user(session, identity)


DatabaseAccess = Annotated[tuple, Depends(authorized, scope='function')]


def may_read(user, scope, owner_role=None, *, assigned_role=None):
    return can_read(Visibility(scope=scope, role=owner_role), Viewer(True,
        role=Role(assigned_role) if assigned_role else None, teacher=user.teacher))
