from typing import Literal
from uuid import UUID
from pydantic import Field, model_validator

from .api import AnalysisView
from .models import AnalysisRevision, AnalysisStart, Contract, ElementAssessment, Fact, Id, Manifest, Text, VersionRef
from .research import CatalogEntry
from .models import SourceSpan

Framework = Literal['four_elements','three_stages']
Engine = Literal['local','model']


class StartCase(AnalysisStart):
    case: VersionRef | None = None
    upload_ids: list[UUID] = Field(default_factory=list,max_length=8)
    framework: Framework = 'four_elements'
    engine: Engine = 'model'

    @model_validator(mode='after')
    def has_input(self):
        if not (self.case or self.text or self.upload_ids or self.material_ids):
            raise ValueError('case, text or material required')
        return self


class Passage(Contract):
    id: Id
    title: Text
    locator: Text
    text: Text


class Basis(Contract):
    entry: CatalogEntry
    span: SourceSpan


class Question(Contract):
    id: Id
    prompt: Text


class FactChange(Contract):
    id: Id
    before: Fact | None
    after: Fact | None


class Report(AnalysisRevision):
    manifest: Manifest | None = None
    reason: Text
    framework: Framework
    engine: Engine
    evidence: list[Basis]
    limits: list[Text]
    questions_answered: dict[str,str]
    model_name: str
    material_refs: list[Id]
    parent_version: int | None
    fact_changes: list[FactChange]
    general_issues: list[ElementAssessment]


class CaseView(AnalysisView):
    result: Report | None = None
    candidate_ids: list[Id] = Field(default_factory=list)
    title: Text
    stage: Text
    engine: Engine
    framework: Framework
    manifest: Manifest
    materials: list[Passage]
    facts: list[Fact]
    questions: list[Question]
    versions: list[int]
    message: str
    cursor: str


class AnalysisCommand(Contract):
    expected_revision: int = Field(ge=0)
    operation: Literal['pause','continue','cancel','retry','use_local']


class CaseOption(Contract):
    ref: VersionRef
    title: Text
    status: str
