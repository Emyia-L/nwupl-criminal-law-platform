from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request
from pydantic import Field
from contracts.api import ComparisonRequest, ExerciseSubmit
from contracts.models import Contract, Id, Review
from contracts.study import Advance, Ask, Card, CompareView, CourseCatalog, Feedback, History, Progress
from ..auth import DatabaseAccess as Access, require_teacher
from ..errors import ApiFailure
from .activities import history
from .comparison import compare
from .editions import card, catalog, edition, review
from .practice import submit
from .tutor import advance, owned, start

router = APIRouter(prefix='/api/v1',tags=['study'])
Key = Annotated[str,Header(alias='Idempotency-Key',min_length=8,max_length=128)]
Version = Annotated[int | None,Query(ge=1,alias='edition')]


class Release(Contract):
    checksum: str = Field(pattern=r'^[0-9a-f]{64}$')


@router.get('/catalog',response_model=CourseCatalog)
async def get_catalog(access: Access,version: Version=None):
    return catalog(await edition(access,version,required=version is not None))


@router.get('/crimes/{crime_id}',response_model=Card)
async def get_crime(crime_id: Id,access: Access,version: Version=None):
    return card(await edition(access,version),crime_id)


@router.post('/comparisons',response_model=CompareView)
async def comparison(body: ComparisonRequest,access: Access,version: Version=None):
    return compare(await edition(access,version),body)


@router.get('/study-editions/{version}/review')
async def review_material(version:int,access:Access):
    require_teacher(access[1])
    row = await edition(access,version)
    return dict(checksum=row.checksum,review=review(row),**row.payload)


@router.post('/study-editions/{version}/release',response_model=Review)
async def release(version:int,body:Release,access:Access):
    require_teacher(access[1])
    row = await edition(access,version,lock=True)
    if body.checksum != row.checksum:
        raise ApiFailure('VERSION_CONFLICT',409,'资料已变化，请核对当前课程版本。')
    if not row.reviewer_id:
        row.reviewer_id,row.reviewed_at = access[1].id,datetime.now(timezone.utc)
    return review(row)


@router.post('/study',response_model=Progress)
async def ask(body:Ask,request:Request,access:Access,key:Key):
    return await start(access,body,key,request.app.state.model_runtime)


@router.get('/study/{session_id}',response_model=Progress)
async def progress(session_id:UUID,access:Access):
    record,_ = await owned(access,session_id)
    return record.payload['current']


@router.post('/study/{session_id}/steps',response_model=Progress)
async def step(session_id:UUID,body:Advance,access:Access,key:Key):
    return await advance(access,session_id,body,key)


@router.post('/exercises/attempts',response_model=Feedback)
async def attempt(body:ExerciseSubmit,access:Access,key:Key):
    return await submit(access,body,key)


@router.get('/learning',response_model=History)
async def learning(access:Access,cursor:UUID | None=None):
    return await history(access,cursor)
