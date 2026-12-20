"""Metadata-only audit spans; never persist prompts, outputs or exception messages."""
import asyncio
from dataclasses import asdict, is_dataclass, dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from time import perf_counter
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import update
import openai
from agentscope.exception import StructuredOutputError

from contracts.models import Id, Role, VersionRef
from ..storage.models import RuntimeSpan
from .config import RuntimeFailure


class RunContext(BaseModel):
    model_config = ConfigDict(frozen=True, extra='forbid')
    trace_id: UUID = Field(default_factory=uuid4)
    request_id: UUID = Field(default_factory=uuid4)
    parent_id: UUID | None = None
    session_id: UUID | None = None
    owner_id: Id | None = None
    role: Role | None = None
    input_versions: tuple[VersionRef, ...] = ()


@dataclass
class Outcome:
    value: object
    usage: dict | None = None


def json_value(value):
    if isinstance(value, BaseModel):
        return value.model_dump(mode='json')
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    return str(value)


def fingerprint(value):
    data = json.dumps(value, default=json_value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':')).encode('utf-8')
    return dict(digest=sha256(data).hexdigest(), bytes=len(data))


def safe_usage(usage):
    result = {key: value for key, value in (usage or {}).items()
        if key in {'input_tokens', 'output_tokens', 'total_tokens'}
        and type(value) is int and value >= 0}
    if 'total_tokens' not in result and {'input_tokens', 'output_tokens'} <= result.keys():
        result['total_tokens'] = result['input_tokens'] + result['output_tokens']
    return result


def classify(error):
    if isinstance(error, RuntimeFailure):
        return error
    if isinstance(error, (TimeoutError, openai.APITimeoutError)):
        return RuntimeFailure('MODEL_TIMEOUT', True)
    if isinstance(error, openai.RateLimitError):
        return RuntimeFailure('MODEL_RATE_LIMIT', True)
    if isinstance(error, openai.AuthenticationError):
        return RuntimeFailure('MODEL_AUTH_FAILED')
    if isinstance(error, openai.PermissionDeniedError):
        return RuntimeFailure('MODEL_ACCESS_DENIED')
    if isinstance(error, openai.APIConnectionError) or isinstance(error, openai.InternalServerError):
        return RuntimeFailure('MODEL_UNAVAILABLE', True)
    if isinstance(error, openai.BadRequestError):
        return RuntimeFailure('MODEL_REQUEST_INVALID')
    if isinstance(error, (ValidationError, StructuredOutputError)):
        return RuntimeFailure('MODEL_OUTPUT_INVALID')
    return RuntimeFailure('MODEL_FAILED')


class DatabaseRunStore:
    def __init__(self, database):
        self.database = database

    async def start(self, fields):
        async with self.database.transaction() as session:
            session.add(RuntimeSpan(**fields))

    async def finish(self, id, fields):
        async with self.database.transaction() as session:
            result = await session.execute(update(RuntimeSpan).where(
                RuntimeSpan.id == id, RuntimeSpan.status == 'running').values(**fields))
            if result.rowcount != 1:
                raise RuntimeError('SPAN_NOT_RUNNING')


class MemoryRunStore:
    """Explicit test/probe sink. Application startup always uses PostgreSQL."""
    def __init__(self):
        self.rows = {}

    async def start(self, fields):
        self.rows[fields['id']] = dict(fields)

    async def finish(self, id, fields):
        self.rows[id].update(fields)


class RunRecorder:
    def __init__(self, store):
        self.store = store

    async def _write(self, action, *args):
        try:
            await action(*args)
        except asyncio.CancelledError:
            raise
        except Exception:
            raise RuntimeFailure('RUN_RECORD_UNAVAILABLE') from None

    async def run(self, *, context: RunContext, engine: Literal['langgraph', 'agentscope', 'shared'],
                  kind: Literal['model', 'tool', 'workflow'], operation: str, inputs, action,
                  model=None, timeout=40, max_retries=0, bind_context=False):
        call_id = uuid4()
        stamp = fingerprint(inputs)
        for attempt in range(1, max_retries + 2):
            id = uuid4()
            await self._write(self.store.start, dict(id=id, call_id=call_id,
                **context.model_dump(exclude={'input_versions'}), engine=engine, kind=kind,
                operation=operation, model=model, attempt=attempt, status='running',
                input_versions=[v.model_dump(mode='json') for v in context.input_versions],
                input_digest=stamp['digest'], input_bytes=stamp['bytes'], usage={},
                started_at=datetime.now(timezone.utc)))
            start = perf_counter()
            failure = None
            try:
                async with asyncio.timeout(timeout):
                    outcome = await action(context.model_copy(update={'parent_id': id})) if bind_context else await action()
                output = fingerprint(outcome.value)
                fields = dict(status='succeeded', output_digest=output['digest'], output_bytes=output['bytes'],
                    usage=safe_usage(outcome.usage), error_code=None)
            except asyncio.CancelledError:
                fields = dict(status='cancelled', error_code='RUN_CANCELLED')
                fields.update(finished_at=datetime.now(timezone.utc), duration_ms=int((perf_counter()-start)*1000))
                await asyncio.shield(self._write(self.store.finish, id, fields))
                raise
            except Exception as exc:
                failure = classify(exc) if kind == 'model' else (
                    exc if isinstance(exc, RuntimeFailure) else RuntimeFailure('TOOL_FAILED' if kind == 'tool' else 'WORKFLOW_FAILED'))
                fields = dict(status='failed', error_code=failure.code)
            fields.update(finished_at=datetime.now(timezone.utc), duration_ms=int((perf_counter()-start)*1000))
            await self._write(self.store.finish, id, fields)
            if failure is None:
                return outcome.value
            if not failure.retryable or attempt > max_retries:
                raise failure from None
            await asyncio.sleep(min(0.25 * attempt, 1))

    async def workflow(self, *, context, engine, operation, inputs, action, timeout=180):
        async def wrapped(child_context):
            return Outcome(await action(child_context))
        return await self.run(context=context, engine=engine, kind='workflow', operation=operation,
            inputs=inputs, action=wrapped, timeout=timeout, bind_context=True)
