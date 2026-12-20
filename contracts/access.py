"""Identity and participant-scoped materials; no caller-supplied actor capabilities."""
from typing import Literal
from uuid import UUID
from .models import Contract, Id, Text, VersionRef, Role, Material


class DemoIdentity(Contract):
    id: Id
    display_name: Text
    role: Literal['student', 'teacher', 'project_owner']


class IdentityView(DemoIdentity):
    auth_version: int
    permissions: list[str]


class TrialMaterialsView(Contract):
    trial_id: UUID
    case: VersionRef
    role: Role | None
    public_materials: list[Material]
    role_materials: list[Material]
    role_instructions: Text | None
