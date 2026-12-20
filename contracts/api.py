"""Transport DTOs. Server identity must never be taken from request bodies."""
from typing import Literal
from datetime import date
from uuid import UUID
from pydantic import Field
from .research import CatalogEntry, SourceCategory
from .models import (Contract, Id, Text, VersionRef, Role, RunStatus, Stage, Fact,
    Crime, KnowledgePoint, TeachingCase, SourceSpan, AnalysisRevision, AgentAction,
    ScoreItem, Rubric, TeacherGuide, TrialPackage, Citation, LegalSource, RoleCard)


class SessionView(Contract):
    session_id: UUID
    kind: Literal["analysis", "trial"]
    status: RunStatus
    revision: int = Field(ge=0)
    case: VersionRef
    stage: Stage | None = None
    speaker: Role | None = None
    pending_question_ids: list[Id] = Field(default_factory=list)
    checkpoint_id: Id | None = None


class AnalysisView(Contract):
    session: SessionView
    result: AnalysisRevision | None = None


class TrialView(Contract):
    session: SessionView
    public_material_ids: list[Id]
    mode: Literal["observe", "student_prosecutor", "student_defender"]
    allowed_actions: list[str]
    generation: int = Field(ge=0)


class VisibleEvent(Contract):
    event_id: UUID
    session_id: UUID
    cursor: str
    event: Literal["status.changed", "input.required", "action.accepted", "stage.changed", "run.failed", "run.completed", "analysis.updated", "evaluation.ready"]
    revision: int = Field(ge=0)
    stage: Stage | None = None
    action: AgentAction | None = None
    message: Text | None = None


class SearchRequest(Contract):
    category: SourceCategory | None = None
    query: str = Field(min_length=1, max_length=500)
    mode: Literal['auto', 'exact', 'hybrid'] = 'auto'
    source_version_ids: list[Id] = Field(default_factory=list)
    occurred_on: date | None = None
    jurisdiction: str | None = Field(default=None, max_length=100)
    limit: int = Field(default=10,ge=1,le=30)


class SearchHit(Contract):
    span: SourceSpan
    title: Text
    citation: Citation
    applicability_note: Text
    source: CatalogEntry
    method: Literal['exact','hybrid']
    scores: dict[str, float] = Field(default_factory=dict)


class SearchResults(Contract):
    items: list[SearchHit]
    next_cursor: str | None = None


class CatalogView(Contract):
    crimes: list[Crime]
    knowledge_points: list[KnowledgePoint]


class CasesView(Contract):
    items: list[TeachingCase]
    next_cursor: str | None = None


class UploadResult(Contract):
    upload_id: UUID
    status: Literal["queued", "parsed", "unsupported", "failed"]
    material_ids: list[Id]
    message: Text


class EvaluationView(Contract):
    evaluation_id: UUID
    trial_id: UUID
    rubric: VersionRef
    items: list[ScoreItem]
    total: float | None = Field(default=None,ge=0,le=100)
    coverage: float = Field(ge=0,le=1)
    supersedes: UUID | None = None


class EvaluationCorrection(Contract):
    expected_evaluation_id: UUID
    items: list[ScoreItem]
    reason: Text


class ExportRequest(Contract):
    session_id: UUID
    kind: Literal["analysis", "trial", "review"]
    format: Literal["docx", "json"]


class ExportView(Contract):
    export_id: UUID
    status: Literal["queued", "ready", "failed"]
    download_url: str | None = None


class ContentDraft(Contract):
    expected_version: int = Field(ge=0)
    content: Crime | KnowledgePoint | TeachingCase | TeacherGuide | TrialPackage | Rubric | LegalSource | RoleCard


class PublishRequest(Contract):
    expected_version: int = Field(ge=1)
    review_note: Text


class ContentView(Contract):
    ref: VersionRef
    status: Literal["draft", "pending_review", "published", "archived"]
    kind: str | None = None
    title: Text | None = None


class ContentDetail(Contract):
    content: Crime | KnowledgePoint | TeachingCase | TeacherGuide | TrialPackage | Rubric | LegalSource | RoleCard


class ContentList(Contract):
    items: list[ContentView]
    next_cursor: str | None = None


class ComparisonRequest(Contract):
    crime_ids: list[Id] = Field(min_length=2, max_length=4)
    depth: Literal["intro", "review", "advanced"] = "review"


class TrialPackageRequest(Contract):
    case: VersionRef
    analysis_revision: VersionRef | None = None
    selected_material_ids: list[Id] = Field(min_length=1)


class TrialPackageView(Contract):
    package: VersionRef
    case: VersionRef
    review_status: Literal["draft", "pending_review", "published", "archived"]
    public_material_ids: list[Id]


class ExerciseSubmit(Contract):
    exercise: VersionRef
    answer: Text


class ExerciseFeedback(Contract):
    attempt_id: UUID
    exercise: VersionRef
    feedback: Text
    knowledge_ids: list[Id]
    revealed: bool


class StudyRequest(Contract):
    crime_id: Id
    depth: Literal["intro", "review", "advanced"]
    question: Text
    reveal_answer: bool = False


class StudyResponse(Contract):
    answer: Text
    citations: list[Citation]
    revealed: bool


class Activity(Contract):
    id: UUID
    activity: Literal["study", "exercise", "analysis", "trial", "review"]
    target: VersionRef
    message: Text


class LearningView(Contract):
    activities: list[Activity]
    recommended_knowledge_ids: list[Id]


API_MODELS = [SessionView,AnalysisView,TrialView,VisibleEvent,SearchRequest,SearchHit,SearchResults,
    CatalogView,CasesView,UploadResult,EvaluationView,EvaluationCorrection,ExportRequest,ExportView,
    ContentDraft,PublishRequest,ContentView,ExerciseSubmit,ExerciseFeedback,StudyRequest,StudyResponse,
    Activity,LearningView,ContentDetail,ContentList,ComparisonRequest,TrialPackageRequest,TrialPackageView]
