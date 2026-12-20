"""T009 development transport surface, separate from the 35 planned business operations."""
from typing import Literal
from uuid import UUID
from pydantic import Field
from .models import Contract, Id, Text, RunStatus
from .api import VisibleEvent


class ProbeCreate(Contract):
    label: str = Field(default='会话通信验证', min_length=1, max_length=200)


class PendingQuestion(Contract):
    id: Id
    prompt: Text


class Submission(Contract):
    question_id: Id
    answer: Text | None
    cannot_answer: bool


class InteractionView(Contract):
    session_id: UUID
    kind: Literal['transport_probe']
    label: str
    status: RunStatus
    revision: int
    generation: int
    pending_questions: list[PendingQuestion]
    submissions: list[Submission]
    history: list[VisibleEvent]
    cursor: str
    events_url: str
