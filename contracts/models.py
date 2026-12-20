"""T002/T005: strict structures, shared invariants and public projections."""
from datetime import date
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

Id = Annotated[str, Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")]
Text = Annotated[str, Field(min_length=1, max_length=24000)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True, str_strip_whitespace=True)


class Role(StrEnum):
    JUDGE = "judge"
    PROSECUTOR = "prosecutor"
    DEFENDER = "defender"
    WITNESS = "witness"


class Access(StrEnum):
    PUBLIC = "public"
    ROLE = "role_private"
    TEACHER = "teacher_private"


class Visibility(Contract):
    scope: Access
    role: Role | None = None

    @model_validator(mode="after")
    def role_required(self):
        if (self.scope == Access.ROLE) != (self.role is not None):
            raise ValueError("role must be set exactly for role_private")
        return self


class VersionRef(Contract):
    id: Id
    version: Annotated[int, Field(ge=1)]


class Review(Contract):
    status: Literal["draft", "pending_review", "published", "archived"] = "draft"
    reviewer_id: Id | None = None
    reviewed_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def published_requires_review(self):
        if self.status in {"published", "archived"} and not (self.reviewer_id and self.reviewed_at):
            raise ValueError("published content requires an attributable review")
        return self


class SourceSpan(Contract):
    id: Id
    source: VersionRef
    locator: Text
    text: Text
    urls: list[HttpUrl] = Field(default_factory=list, exclude_if=lambda value: not value)
    page: Annotated[int, Field(ge=1)] | None = None


class LegalSource(Contract):
    ref: VersionRef
    title: Text
    kind: Literal["statute", "judicial_interpretation", "case", "commentary", "course_material"]
    url: HttpUrl | None = None
    published_on: date | None = None
    effective_on: date | None = None
    # Omit absent extension fields to preserve checksums of legacy source versions.
    effective_until: date | None = Field(default=None, exclude_if=lambda value: value is None)
    jurisdiction: Text | None = Field(default=None, exclude_if=lambda value: value is None)
    filename: Text | None = Field(default=None, exclude_if=lambda value: value is None)
    verified_on: date
    verification: Literal["passage_checked", "pending_effect_check", "verified_applicable"]
    consolidation_note: Text
    spans: list[SourceSpan] = Field(min_length=1)
    review: Review = Field(default_factory=Review)

    @field_validator("url", mode="before")
    @classmethod
    def empty_url(cls, value):
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def matching_source(self):
        if self.effective_on and self.effective_until and self.effective_until < self.effective_on:
            raise ValueError("end date precedes effective date")
        if any(s.source != self.ref for s in self.spans):
            raise ValueError("span references must match source version")
        if len({s.id for s in self.spans}) != len(self.spans):
            raise ValueError("duplicate span ids")
        return self


class Citation(Contract):
    span_id: Id
    quoted_text: Text | None = None
    claim: Text
    existence: Literal["unchecked", "verified", "invalid"] = "unchecked"
    support: Literal["unchecked", "supports", "partial", "unsupported"] = "unchecked"


class Crime(Contract):
    ref: VersionRef
    name: Text
    chapter: Text
    source_refs: list[VersionRef]
    knowledge_ids: list[Id] = Field(default_factory=list)
    related_crime_ids: list[Id] = Field(default_factory=list)
    review: Review = Field(default_factory=Review)


class KnowledgePoint(Contract):
    ref: VersionRef
    title: Text
    crime_ids: list[Id]
    normative_explanation: Text
    course_viewpoint: Text
    citations: list[Citation]
    review: Review = Field(default_factory=Review)


class Material(Contract):
    id: Id
    title: Text
    text: Text
    visibility: Visibility
    origin: Literal["synthetic", "official_source", "user_supplied"]


class Fact(Contract):
    id: Id
    text: Text
    status: Literal["explicit", "disputed", "missing", "user_supplement", "hypothesis"]
    material_ids: list[Id] = Field(default_factory=list)


class TeachingCase(Contract):
    ref: VersionRef
    title: Text
    origin: Literal["synthetic", "official_case", "user_supplied"]
    background: Text
    crime_ids: list[Id]
    materials: list[Material] = Field(min_length=1)
    facts: list[Fact]
    review: Review = Field(default_factory=Review)

    @model_validator(mode="after")
    def public_only(self):
        if any(m.visibility.scope != Access.PUBLIC for m in self.materials):
            raise ValueError("TeachingCase is a public object; split private records")
        ids = {m.id for m in self.materials}
        if len(ids) != len(self.materials):
            raise ValueError("duplicate material ids")
        if any(set(f.material_ids) - ids for f in self.facts):
            raise ValueError("fact references unknown material")
        return self


class RoleCard(Contract):
    case: VersionRef
    role: Role
    instructions: Text
    private_materials: list[Material]
    may_invent_facts: Literal[False] = False

    @model_validator(mode="after")
    def owned_materials(self):
        if any(m.visibility != Visibility(scope=Access.ROLE, role=self.role) for m in self.private_materials):
            raise ValueError("role card can only carry this role's private materials")
        return self


class TeacherGuide(Contract):
    case: VersionRef
    objectives: list[Text] = Field(min_length=1)
    accepted_paths: list[Text] = Field(min_length=1)
    missing_questions: list[Text]
    forbidden_assumptions: list[Text]
    citations: list[Citation] = Field(min_length=1)
    witness_limits: Text
    review: Review = Field(default_factory=lambda: Review(status="pending_review"))


class Stage(StrEnum):
    PREPARATION = "preparation"
    OPENING = "opening"
    INVESTIGATION = "investigation"
    DEBATE = "debate"
    CLOSING = "closing"
    FINISHED = "finished"


class ActionType(StrEnum):
    SPEAK = "speak"
    ASK_WITNESS = "ask_witness"
    PRESENT = "present_material"
    REQUEST_STAGE = "request_stage"
    ANSWER = "answer"


class StageRule(Contract):
    stage: Stage
    allowed_roles: list[Role] = Field(min_length=1)
    allowed_actions: list[ActionType] = Field(min_length=1)
    max_turns: Annotated[int, Field(ge=1, le=40)]
    completion: Text


class TrialPackage(Contract):
    ref: VersionRef
    case: VersionRef
    public_material_ids: list[Id]
    role_card_refs: dict[Role, VersionRef]
    source_refs: list[VersionRef]
    rubric: VersionRef
    stages: list[StageRule] = Field(min_length=1)
    review: Review = Field(default_factory=Review)

    @model_validator(mode="after")
    def all_roles(self):
        if set(self.role_card_refs) != set(Role):
            raise ValueError("all four role cards required")
        stages = [s.stage for s in self.stages]
        if len(set(stages)) != len(stages) or Stage.FINISHED in stages:
            raise ValueError("script stages must be unique and nonterminal")
        return self


class ElementAssessment(Contract):
    name: Text
    state: Literal["supported", "unsupported", "insufficient", "disputed"]
    fact_ids: list[Id]
    citations: list[Citation]
    explanation: Text


class CandidateAnalysis(Contract):
    crime_id: Id
    elements: list[ElementAssessment] = Field(min_length=1)
    counterarguments: list[Text]
    general_part_checks: list[Text]
    conclusion: Text


class AnalysisRevision(Contract):
    ref: VersionRef
    parent_revision_id: Id | None = None
    facts: list[Fact]
    candidates: list[CandidateAnalysis]
    assumptions: list[Text]
    unresolved: list[Text]
    changes: list[Text]


class RunStatus(StrEnum):
    CREATED = "created"
    RUNNING = "running"
    WAITING = "waiting_input"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Manifest(Contract):
    case: VersionRef
    sources: list[VersionRef]
    prompt: VersionRef
    model: Text
    rubric: VersionRef | None = None


class AnalysisSession(Contract):
    id: UUID
    owner_id: Id
    manifest: Manifest
    status: RunStatus
    revision: int = Field(ge=0)
    pending_question_ids: list[Id] = Field(default_factory=list)
    checkpoint_id: Id | None = None

    @model_validator(mode="after")
    def waiting_requires_questions(self):
        if self.status == RunStatus.WAITING and not self.pending_question_ids:
            raise ValueError("waiting analysis must expose pending questions")
        return self


class TrialSession(Contract):
    id: UUID
    owner_id: Id
    package: VersionRef
    manifest: Manifest
    mode: Literal["observe", "student_prosecutor", "student_defender"]
    status: RunStatus
    stage: Stage
    speaker: Role | None
    revision: int = Field(ge=0)
    generation: int = Field(ge=0)
    student_role: Literal[Role.PROSECUTOR, Role.DEFENDER] | None

    @model_validator(mode="after")
    def consistent(self):
        expected = {"observe": None, "student_prosecutor": Role.PROSECUTOR, "student_defender": Role.DEFENDER}[self.mode]
        if self.student_role != expected:
            raise ValueError("student role inconsistent with mode")
        if self.status == RunStatus.WAITING and self.speaker != self.student_role:
            raise ValueError("waiting is only for the student's current turn")
        if self.status == RunStatus.WAITING and self.student_role is None:
            raise ValueError("observe mode cannot wait for a student")
        if self.status == RunStatus.COMPLETED and (self.stage != Stage.FINISHED or self.speaker is not None):
            raise ValueError("completed trial must be finished without speaker")
        return self


class AgentAction(Contract):
    role: Role
    action: ActionType
    text: Text
    material_ids: list[Id] = Field(default_factory=list)
    span_ids: list[Id] = Field(default_factory=list)
    reply_to_event_id: UUID | None = None
    target_role: Role | None = None
    requested_stage: Stage | None = None

    @model_validator(mode="after")
    def action_fields(self):
        if (self.action == ActionType.REQUEST_STAGE) != (self.requested_stage is not None):
            raise ValueError("requested_stage belongs only to request_stage")
        if self.action == ActionType.ASK_WITNESS and self.target_role != Role.WITNESS:
            raise ValueError("question must target witness")
        if self.action == ActionType.PRESENT and not self.material_ids:
            raise ValueError("presentation requires material ids")
        return self


class TrialEvent(Contract):
    event_id: UUID
    session_id: UUID
    sequence: int = Field(ge=1)
    revision: int = Field(ge=0)
    generation: int = Field(ge=0)
    type: Literal["status.changed", "input.required", "action.accepted", "stage.changed", "run.failed", "run.completed"]
    visibility: Visibility
    created_at: AwareDatetime
    stage: Stage
    action: AgentAction | None = None
    message: Text | None = None

    @model_validator(mode="after")
    def action_payload(self):
        if (self.type == "action.accepted") != (self.action is not None):
            raise ValueError("action payload belongs exactly to action.accepted")
        return self


class Criterion(Contract):
    id: Id
    title: Text
    weight: int = Field(ge=1, le=100)
    anchors: dict[Literal["0", "1", "2", "3", "4"], Text]

    @model_validator(mode="after")
    def complete_anchors(self):
        if set(self.anchors) != {"0", "1", "2", "3", "4"}:
            raise ValueError("anchors 0 through 4 required")
        return self


class Rubric(Contract):
    ref: VersionRef
    role: Literal[Role.PROSECUTOR, Role.DEFENDER]
    criteria: list[Criterion] = Field(min_length=1)
    accepted_disagreement: Text
    review: Review = Field(default_factory=lambda: Review(status="pending_review"))

    @model_validator(mode="after")
    def weights(self):
        if sum(c.weight for c in self.criteria) != 100:
            raise ValueError("rubric weights must sum to 100")
        if len({c.id for c in self.criteria}) != len(self.criteria):
            raise ValueError("duplicate criterion ids")
        return self


class ScoreItem(Contract):
    criterion_id: Id
    level: int | None = Field(default=None, ge=0, le=4)
    observed: bool
    event_ids: list[UUID]
    reason: Text
    improvement: Text

    @model_validator(mode="after")
    def evidence(self):
        if self.observed != (self.level is not None):
            raise ValueError("unobserved items cannot carry a score")
        if self.observed and not self.event_ids:
            raise ValueError("scored item requires student's event evidence")
        return self


class Evaluation(Contract):
    id: UUID
    trial_id: UUID
    rubric: VersionRef
    items: list[ScoreItem]
    model_manifest: Manifest
    supersedes: UUID | None = None
    reviewer_id: Id | None = None


class LearningRecord(Contract):
    id: UUID
    owner_id: Id
    activity: Literal["study", "exercise", "analysis", "trial", "review"]
    target: VersionRef
    session_id: UUID | None = None
    created_at: AwareDatetime
    knowledge_ids: list[Id]


class AnalysisStart(Contract):
    case: VersionRef
    text: Text | None = None
    material_ids: list[Id] = Field(default_factory=list)
    mode: Literal["guided", "direct"] = "guided"


class AnalysisInput(Contract):
    expected_revision: int = Field(ge=0)
    answers: dict[Id, Text]
    cannot_answer: list[Id] = Field(default_factory=list)

    @model_validator(mode="after")
    def no_overlap(self):
        if set(self.answers) & set(self.cannot_answer):
            raise ValueError("a question cannot be answered and declined")
        if not self.answers and not self.cannot_answer:
            raise ValueError("answer or explicitly decline a question")
        return self


class FactRevision(Contract):
    expected_revision: int = Field(ge=0)
    facts: list[Fact] = Field(min_length=1)
    reason: Text


class TrialStart(Contract):
    package: VersionRef
    mode: Literal["observe", "student_prosecutor", "student_defender"]


class StudentAction(Contract):
    expected_revision: int = Field(ge=0)
    generation: int = Field(ge=0)
    action: AgentAction


class ControlRequest(Contract):
    expected_revision: int = Field(ge=0)
    operation: Literal["pause", "continue", "cancel", "retry"]


class ForkRequest(Contract):
    checkpoint_id: Id
    reason: Text


class Accepted(Contract):
    session_id: UUID
    status: RunStatus
    revision: int = Field(ge=0)
    events_url: str


class ErrorResponse(Contract):
    request_id: UUID
    code: Literal["VALIDATION_ERROR", "UNAUTHENTICATED", "FORBIDDEN", "NOT_FOUND", "VERSION_CONFLICT", "INVALID_STATE", "IDEMPOTENCY_CONFLICT", "CONTENT_NOT_PUBLISHED", "UNKNOWN_REFERENCE", "MODEL_UNAVAILABLE", "EVENT_CURSOR_EXPIRED", "INTERNAL_ERROR"]
    message: Text
    retryable: bool


SCHEMA_MODELS = [Visibility, VersionRef, Review, SourceSpan, LegalSource, Citation, Crime,
    KnowledgePoint, Material, Fact, TeachingCase, RoleCard, TeacherGuide, StageRule, TrialPackage,
    ElementAssessment, CandidateAnalysis, AnalysisRevision, Manifest, AnalysisSession,
    TrialSession, AgentAction, TrialEvent, Criterion, Rubric, ScoreItem, Evaluation,
    LearningRecord, AnalysisStart, AnalysisInput, FactRevision, TrialStart, StudentAction,
    ControlRequest, ForkRequest, Accepted, ErrorResponse]
