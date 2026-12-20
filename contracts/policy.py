"""Pure domain guards; transport authentication and database scoping come later."""
from dataclasses import dataclass

from .models import Access, AgentAction, Role, RunStatus, TrialSession, Visibility


@dataclass(frozen=True)
class Viewer:
    session_authorized: bool
    role: Role | None = None
    teacher: bool = False
    evaluator: bool = False


def can_read(visibility: Visibility, viewer: Viewer) -> bool:
    if not viewer.session_authorized:
        return False
    if visibility.scope == Access.PUBLIC:
        return True
    if visibility.scope == Access.TEACHER:
        return viewer.teacher or viewer.evaluator
    # Teacher does not implicitly get every private role note.
    return viewer.role == visibility.role


def guard_student_action(session: TrialSession, action: AgentAction, revision: int, generation: int):
    if revision != session.revision or generation != session.generation:
        raise ValueError("VERSION_CONFLICT")
    if session.status != RunStatus.WAITING:
        raise ValueError("INVALID_STATE")
    if action.role != session.student_role or action.role != session.speaker:
        raise ValueError("FORBIDDEN")


def can_commit_generation(session: TrialSession, generation: int) -> bool:
    return session.status == RunStatus.RUNNING and session.generation == generation
