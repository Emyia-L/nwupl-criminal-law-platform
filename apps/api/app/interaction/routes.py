"""Explicit development endpoints; SSE is a read projection, not a command channel."""
import asyncio
from time import monotonic
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Request
from fastapi.responses import StreamingResponse
from contracts.models import Accepted, AnalysisInput, ControlRequest, ErrorResponse
from contracts.interaction import InteractionView, ProbeCreate
from .service import ApiFailure
from ..auth import AuthenticatedUserId

router = APIRouter(prefix='/api/v1/dev/interaction-sessions', tags=['development-interaction'], responses={
    401: {'model': ErrorResponse}, 404: {'model': ErrorResponse}, 409: {'model': ErrorResponse},
    422: {'model': ErrorResponse}, 500: {'model': ErrorResponse},
})
UserHeader = AuthenticatedUserId
CommandKey = Annotated[str, Header(alias='Idempotency-Key', pattern=r'^[A-Za-z0-9._:-]{8,128}$')]


@router.post('', response_model=Accepted, status_code=202)
async def create_probe(body: ProbeCreate, request: Request, key: CommandKey, user: UserHeader = None):
    return await request.app.state.session_service.create_probe(user, key, body)


@router.get('/{session_id}', response_model=InteractionView)
async def snapshot(session_id: UUID, request: Request, user: UserHeader = None):
    return await request.app.state.session_service.snapshot(user, session_id)


@router.post('/{session_id}/inputs', response_model=Accepted, status_code=202)
async def submit_input(session_id: UUID, body: AnalysisInput, request: Request, key: CommandKey, user: UserHeader = None):
    return await request.app.state.session_service.submit_input(user, session_id, key, body)


@router.post('/{session_id}/control', response_model=Accepted, status_code=202)
async def control(session_id: UUID, body: ControlRequest, request: Request, key: CommandKey, user: UserHeader = None):
    return await request.app.state.session_service.control_probe(user, session_id, key, body)


def event_frame(event):
    return f'id: {event.cursor}\nevent: {event.event}\ndata: {event.model_dump_json()}\n\n'


@router.get('/{session_id}/events', response_class=StreamingResponse,
    responses={200: {'content': {'text/event-stream': {'schema': {'type': 'string'}}}},
               410: {'model': ErrorResponse, 'description': '游标失效，重新读取快照'}})
async def events(session_id: UUID, request: Request, user: UserHeader = None,
                 last_event_id: Annotated[str | None, Header(alias='Last-Event-ID', max_length=128)] = None):
    return await stream_events(request.app.state.session_service,session_id,request,user,last_event_id)


async def stream_events(service,session_id,request,user,last_event_id):
    position = await service.open_stream(user, session_id, last_event_id)

    async def stream():
        nonlocal position
        yield ': connected\n\n'
        heartbeat_at = monotonic()
        try:
            while not await request.is_disconnected():
                batch, position, terminal = await service.read_events(user, session_id, position)
                for event in batch:
                    yield event_frame(event)
                if terminal:
                    return
                if monotonic() - heartbeat_at >= request.app.state.settings.event_heartbeat_seconds:
                    yield ': heartbeat\n\n'
                    heartbeat_at = monotonic()
                await asyncio.sleep(request.app.state.settings.event_poll_seconds)
        except ApiFailure as exc:
            error = ErrorResponse(request_id=request.state.request_id, code=exc.code, message=exc.message, retryable=False)
            yield f'event: stream.error\ndata: {error.model_dump_json()}\n\n'
        except asyncio.CancelledError:
            # Disconnect closes only this reader; it never cancels the saved session.
            raise
        except Exception:
            error = ErrorResponse(request_id=request.state.request_id, code='INTERNAL_ERROR',
                message='事件连接暂时不可用，请重新获取会话。', retryable=True)
            yield f'event: stream.error\ndata: {error.model_dump_json()}\n\n'

    return StreamingResponse(stream(), media_type='text/event-stream',
        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})
