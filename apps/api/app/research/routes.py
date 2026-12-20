from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, File, Header, Path, Response, UploadFile
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from contracts.api import SearchRequest, SearchResults, UploadResult
from contracts.models import Id, LegalSource
from contracts.research import CatalogEntry, CitationCheck, CitationFinding, DocumentView, UploadSummary
from ..access.service import AccessService
from ..auth import DatabaseAccess as Access
from ..errors import ApiFailure
from ..storage.models import ContentVersion, ResearchUpload
from .catalog import library, visible_rows
from .citations import check_citation
from .search import search
from .uploads import import_upload, own_upload, upload_document, upload_result

router = APIRouter(prefix='/api/v1', tags=['research'])


async def corpus(access):
    session, user = access
    docs = await library(session, user)
    rows = await session.scalars(select(ResearchUpload).where(ResearchUpload.owner_id == user.id,
                                   ResearchUpload.status == 'parsed').order_by(ResearchUpload.filename, ResearchUpload.id))
    return docs + [upload_document(row) for row in rows]


@router.get('/sources', response_model=list[CatalogEntry])
async def catalog(access: Access):
    return [doc.entry for doc in await corpus(access)]


@router.get('/sources/{source_id}/versions/{version}', response_model=LegalSource)
async def get_source(source_id: Id, version: Annotated[int, Path(ge=1)], access: Access):
    session, user = access
    row = await session.scalar(visible_rows(user).where(ContentVersion.kind == 'source',
                               ContentVersion.id == source_id, ContentVersion.version == version))
    if not row:
        raise ApiFailure('NOT_FOUND', 404, '未找到可访问的法源版本。')
    return AccessService._consistent(row, LegalSource)


@router.get('/sources/passages', response_model=DocumentView)
async def passages(source_id: Id, version: int, category: str, access: Access):
    for doc in await corpus(access):
        if (doc.entry.ref.id, doc.entry.ref.version, doc.entry.category) == (source_id, version, category):
            return DocumentView(entry=doc.entry, spans=doc.spans)
    raise ApiFailure('NOT_FOUND', 404, '未找到可访问的资料版本。')


@router.post('/sources/search', response_model=SearchResults)
async def search_sources(body: SearchRequest, access: Access):
    return await run_in_threadpool(search, await corpus(access), body)


@router.post('/sources/check-citation', response_model=CitationFinding)
async def verify_citation(body: CitationCheck, access: Access):
    return check_citation(await corpus(access), body)


@router.post('/uploads', response_model=UploadResult, status_code=202)
async def upload_material(access: Access, file: Annotated[UploadFile, File()],
                          key: Annotated[str, Header(alias='Idempotency-Key', min_length=8,max_length=128)]):
    session, user = access
    return await import_upload(session, user, key, file)


@router.get('/uploads', response_model=list[UploadSummary])
async def uploads(access: Access):
    session, user = access
    rows = await session.execute(select(ResearchUpload.id.label('upload_id'), ResearchUpload.filename,
        ResearchUpload.status, ResearchUpload.message).where(ResearchUpload.owner_id == user.id)
        .order_by(ResearchUpload.filename, ResearchUpload.id))
    return rows.mappings().all()


@router.get('/uploads/{upload_id}', response_model=UploadResult)
async def upload_status(upload_id: UUID, access: Access):
    return upload_result(await own_upload(*access, upload_id))


@router.get('/uploads/{upload_id}/original', response_class=Response)
async def original(upload_id: UUID, access: Access):
    session, user = access
    row = await own_upload(session, user, upload_id)
    await session.refresh(row, ['original'])
    return Response(row.original, media_type='application/octet-stream', headers={
        'Content-Disposition': "attachment; filename*=UTF-8''" + quote(row.filename, safe=''),
        'X-Content-Type-Options':'nosniff'})
