"""Course authoring structures and the public projections used by the learning workspace."""
from typing import Literal
from uuid import UUID
from pydantic import AwareDatetime, Field, model_validator
from .models import Contract, Crime, Id, Review, SourceSpan, Text, VersionRef
from .api import CatalogView, ExerciseFeedback, StudyRequest, StudyResponse, LearningView, Activity

Depth = Literal['intro','review','advanced']


class Levels(Contract):
    intro: Text
    review: Text
    advanced: Text


class Point(Contract):
    id: Id
    title: Text
    course_note: Text
    source_ids: list[Id] = Field(min_length=1)
    levels: Levels


class Guide(Contract):
    question: Text
    aliases: list[Text]
    hints: list[Text] = Field(min_length=1, max_length=6)
    explanation: Text


class Problem(Contract):
    id: Id
    point_id: Id
    kind: Literal['choice','source','argument']
    prompt: Text
    choices: list[Text]


class Exercise(Problem):
    reference: Text
    rationale: Text
    criteria: list[Text] = Field(min_length=1)

    @model_validator(mode='after')
    def valid_choices(self):
        if self.kind == 'choice' and (len(set(self.choices)) < 2 or self.reference not in self.choices):
            raise ValueError('choice question needs alternatives and a valid key')
        return self


class Lesson(Contract):
    crime: VersionRef
    case_id: Id
    case_version: int = Field(default=1,ge=1,exclude_if=lambda value: value == 1)
    overview: Text
    elements: dict[str,Text]
    penalty: Text
    general: Text
    pitfall: Text
    points: list[Point] = Field(min_length=1)
    guides: dict[Id,Guide]
    exercises: list[Exercise] = Field(min_length=1)


class Dimension(Contract):
    title: Text
    sides: dict[Id,Text]
    check: Text
    source_ids: list[Id] = Field(min_length=1)


class Comparison(Contract):
    crimes: list[Id] = Field(min_length=2,max_length=4)
    levels: Levels
    dimensions: list[Dimension] = Field(min_length=1)


class CoursePack(Contract):
    version: int = Field(ge=1)
    title: Text
    lessons: list[Lesson] = Field(min_length=1)
    comparisons: list[Comparison]

    @model_validator(mode='after')
    def references(self):
        crimes = [l.crime.id for l in self.lessons]
        points = [p.id for l in self.lessons for p in l.points]
        exercises = [e.id for l in self.lessons for e in l.exercises]
        if any(len(values)!=len(set(values)) for values in (crimes,points,exercises)):
            raise ValueError('course ids must be unique')
        for lesson in self.lessons:
            ids = {p.id for p in lesson.points}
            if set(lesson.guides)!=ids or any(e.point_id not in ids for e in lesson.exercises):
                raise ValueError('unknown or missing knowledge point')
        for pair in self.comparisons:
            if len(pair.crimes)!=len(set(pair.crimes)) or set(pair.crimes)-set(crimes):
                raise ValueError('unknown comparison crime')
            if any(set(d.sides)!=set(pair.crimes) for d in pair.dimensions):
                raise ValueError('comparison dimension must describe both sides')
        return self


class Evidence(Contract):
    span: SourceSpan
    title: Text
    url: Text | None = None
    kind: Text
    applicability: Text


class CourseCatalog(CatalogView):
    edition: int | None
    review: Review | None
    outline: dict[str, dict[Id,Text]]


class Card(Crime):
    edition: int
    case_id: Id
    case_version: int
    overview: Text
    elements: dict[str,Text]
    penalty: Text
    general: Text
    pitfall: Text
    points: list[Point]
    questions: dict[Id,Text]
    exercises: list[Problem]
    evidence: list[Evidence]


class CompareView(StudyResponse):
    edition: int
    dimensions: list[Dimension]
    evidence: list[Evidence]


class Ask(StudyRequest):
    edition: int = Field(ge=1)
    mode: Literal['guided','direct'] = 'guided'


class DialogueTurn(Contract):
    reply: str | None = None
    answer: Text


class Progress(StudyResponse):
    session_id: UUID
    edition: int
    point_id: Id
    step: int
    total: int
    mode: Literal['guided','direct']
    question: Text
    crime_id: Id
    dialogue: list[DialogueTurn] = Field(default_factory=list)
    routing: Literal['preset','keyword','model','local_retrieval'] = 'preset'


class Advance(Contract):
    expected_step: int = Field(ge=1)
    action: Literal['hint','reveal']
    reply: str | None = Field(default=None,min_length=1,max_length=2000)


class Feedback(ExerciseFeedback):
    answer: Text
    reference: Text
    criteria: list[Text]
    result: Literal['correct','retry','self_review']
    crime_id: Id


class StudyActivity(Activity):
    trial_id: UUID | None = None
    analysis_id: UUID | None = None
    report_version: int | None = None
    created_at: AwareDatetime
    exercise: VersionRef | None = None
    feedback: str | None = None
    criteria: list[str] = Field(default_factory=list)
    edition: int | None = None
    point_id: Id | None = None
    answer: str | None = None
    reference: str | None = None
    result: str | None = None


class History(LearningView):
    activities: list[StudyActivity]
    next_cursor: UUID | None = None
