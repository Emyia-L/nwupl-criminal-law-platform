from typing import Annotated
from uuid import UUID
from fastapi import APIRouter, BackgroundTasks, Header, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from contracts.analysis import AnalysisCommand, CaseOption, CaseView, StartCase
from contracts.models import Accepted, AnalysisInput, FactRevision
from ..auth import DatabaseAccess, AuthenticatedUserId
from ..interaction.routes import CommandKey, stream_events
from ..storage.models import InteractionSession
from .materials import options

router=APIRouter(prefix='/api/v1',tags=['analysis'])


@router.get('/analysis-cases',response_model=list[CaseOption])
async def analysis_cases(access:DatabaseAccess):
    return await options(*access)


@router.get('/analyses')
async def sessions(access:DatabaseAccess):
    session,user=access
    query=select(InteractionSession).where(InteractionSession.kind=='analysis',InteractionSession.owner_id==user.id)
    if not user.teacher:
        query=query.where(InteractionSession.state['teacher_preview'].as_boolean().is_(False))
    return [dict(id=r.id,title=r.label,status=r.status) for r in await session.scalars(query.order_by(InteractionSession.created_at.desc()))]


def schedule(service,background,user,result):
    accepted,generation=result
    if generation is not None:
        background.add_task(service.work,user,accepted.session_id,generation)
    return accepted


@router.post('/analyses',response_model=Accepted,status_code=202)
async def create(body:StartCase,request:Request,background:BackgroundTasks,user:AuthenticatedUserId,key:CommandKey):
    service=request.app.state.analysis_service
    return schedule(service,background,user,await service.create(user,key,body))


@router.get('/analyses/{session_id}',response_model=CaseView)
async def snapshot(session_id:UUID,request:Request,user:AuthenticatedUserId,version:Annotated[int|None,Query(ge=1)]=None):
    return await request.app.state.analysis_service.snapshot_analysis(user,session_id,version)


async def mutate(session_id,body,request,background,user,key,action):
    service=request.app.state.analysis_service
    result=await service.mutate(user,session_id,key,body,action)
    return schedule(service,background,user,result)


@router.post('/analyses/{session_id}/inputs',response_model=Accepted,status_code=202)
async def inputs(session_id:UUID,body:AnalysisInput,request:Request,background:BackgroundTasks,user:AuthenticatedUserId,key:CommandKey):
    return await mutate(session_id,body,request,background,user,key,'input')


@router.post('/analyses/{session_id}/revisions',response_model=Accepted,status_code=202)
async def revise(session_id:UUID,body:FactRevision,request:Request,background:BackgroundTasks,user:AuthenticatedUserId,key:CommandKey):
    return await mutate(session_id,body,request,background,user,key,'revise')


@router.post('/analyses/{session_id}/control',response_model=Accepted,status_code=202)
async def control(session_id:UUID,body:AnalysisCommand,request:Request,background:BackgroundTasks,user:AuthenticatedUserId,key:CommandKey):
    return await mutate(session_id,body,request,background,user,key,'control')


@router.get('/analyses/{session_id}/events',response_class=StreamingResponse)
async def events(session_id:UUID,request:Request,user:AuthenticatedUserId,
                 cursor:Annotated[str|None,Header(alias='Last-Event-ID',max_length=128)]=None):
    return await stream_events(request.app.state.analysis_service,session_id,request,user,cursor)
