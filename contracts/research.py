"""Versioned catalog and citation views shared by the research API and retrieval pipeline."""
from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import Field
from .models import Contract, Id, Review, SourceSpan, Text, VersionRef


SourceCategory = Literal['statute', 'judicial_interpretation', 'commentary', 'course_material',
                      'official_case', 'synthetic_case', 'user_material']


class CatalogEntry(Contract):
    ref: VersionRef
    title: Text
    category: SourceCategory
    provenance: Text | None = None
    filename: str
    review: Review
    verification: str
    note: Text
    published_on: date | None = None
    effective_on: date | None = None
    effective_until: date | None = None
    jurisdiction: str | None = None
    verified_on: date | None = None
    crime_names: list[str] = Field(default_factory=list)


class CitationCheck(Contract):
    source: VersionRef
    span_id: Id
    quoted_text: Text
    claim: Text


class DocumentView(Contract):
    entry: CatalogEntry
    spans: list[SourceSpan]


class UploadSummary(Contract):
    upload_id: UUID
    filename: str
    status: Literal['parsed', 'unsupported', 'failed']
    message: str


class CitationFinding(Contract):
    existence: Literal['verified', 'invalid']
    support: Literal['supports', 'unsupported', 'uncertain']
    message: Text
    source: CatalogEntry | None = None
    context: list[SourceSpan] = Field(default_factory=list)
