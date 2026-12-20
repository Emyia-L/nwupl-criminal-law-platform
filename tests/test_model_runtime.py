import asyncio
import json
import sys
from uuid import uuid4

import httpx
import pytest
from pydantic import BaseModel, SecretStr, ValidationError
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from agentscope.message import UserMsg, ToolResultState

from apps.api.app.database import Database
from apps.api.app.settings import ROOT, Settings
from apps.api.app.runtime.config import ModelConfig, RuntimeFailure
from apps.api.app.runtime.models import ModelRuntime
from apps.api.app.runtime.records import MemoryRunStore, DatabaseRunStore, RunRecorder, RunContext, Outcome
from apps.api.app.runtime.tools import public_material_tool
from apps.api.app.storage.models import RuntimeSpan
from apps.api.app.storage.seed import read
from contracts.models import TeachingCase, VersionRef
from tools.verify_model_runtime import exercise, mock_transport, RuntimeProbe


def run(awaitable):
    factory = asyncio.SelectorEventLoop if sys.platform == 'win32' else asyncio.new_event_loop
    with asyncio.Runner(loop_factory=factory) as runner:
        return runner.run(awaitable)


def config(**kwargs):
    return ModelConfig(api_key='CREDENTIAL_SENTINEL', base_url='https://mock.invalid/', model='fixture', **kwargs)


@pytest.mark.parametrize('url,expected', [
    ('https://example.com/', 'https://example.com/v1'),
    ('https://example.com/v1/', 'https://example.com/v1'),
    ('https://example.com/proxy/openai/', 'https://example.com/proxy/openai'),
])
def test_endpoint_normalization_and_secret_redaction(url, expected):
    model = ModelConfig(api_key='CREDENTIAL_SENTINEL', base_url=url, model='fixture')
    assert model.base_url == expected
    assert 'CREDENTIAL_SENTINEL' not in repr(model) + model.model_dump_json()


@pytest.mark.parametrize('url', ['https://user:password@example.com/v1', 'https://example.com/?key=private',
                               'http://example.com/v1', 'file:///etc/passwd'])
def test_unsafe_configuration_rejected(url):
    with pytest.raises(ValidationError):
        ModelConfig(api_key='fixture', base_url=url, model='fixture')


def test_missing_config_has_safe_error():
    with pytest.raises(RuntimeFailure, match='MODEL_NOT_CONFIGURED'):
        ModelConfig.from_settings(Settings(_env_file=None, llm_api_key=None))


def test_real_frameworks_share_tools_and_record_metadata_only():
    async def check():
        sink = MemoryRunStore()
        recorder = RunRecorder(sink)
        runtime = ModelRuntime(config(), recorder, transport=httpx.MockTransport(mock_transport))
        context = RunContext(input_versions=(VersionRef(id='C001', version=1),))
        try:
            assert all((await exercise(runtime, recorder, context)).values())
            rows = list(sink.rows.values())
            assert len(rows) == 8 and all(r['status'] == 'succeeded' for r in rows)
            assert {r['engine'] for r in rows} == {'langgraph', 'agentscope'}
            assert all(r['request_id'] == context.request_id for r in rows)
            serialized = json.dumps(rows, default=str, ensure_ascii=False)
            assert 'CREDENTIAL_SENTINEL' not in serialized
            assert '李某将手机放在桌上' not in serialized
            assert all(r['input_versions'] == [{'id': 'C001', 'version': 1}] for r in rows)
            parents = {r['id'] for r in rows if r['kind'] == 'workflow'}
            assert all(r['parent_id'] in parents for r in rows if r['kind'] != 'workflow')
        finally:
            await runtime.close()
    run(check())


@pytest.mark.parametrize('engine', ['langgraph', 'agentscope'])
@pytest.mark.parametrize('status,code,retries', [(401, 'MODEL_AUTH_FAILED', 1),
    (429, 'MODEL_RATE_LIMIT', 2), (503, 'MODEL_UNAVAILABLE', 2)])
def test_provider_errors_are_safe_and_retries_bounded(engine, status, code, retries):
    async def check():
        calls = []
        def transport(request):
            calls.append(True)
            return httpx.Response(status, json={'error': {'message': 'PROVIDER_PRIVATE_SENTINEL', 'type': 'fixture'}})
        sink = MemoryRunStore()
        runtime = ModelRuntime(config(max_retries=1), RunRecorder(sink), transport=httpx.MockTransport(transport))
        try:
            with pytest.raises(RuntimeFailure) as caught:
                if engine == 'langgraph':
                    await runtime.langgraph_chat('PRIVATE_PROMPT_SENTINEL', RunContext())
                else:
                    await runtime.agentscope_model(RunContext())([UserMsg('student', 'PRIVATE_PROMPT_SENTINEL')])
            assert caught.value.code == code
            assert len(calls) == retries
            rows = list(sink.rows.values())
            assert len(rows) == retries and all(r['error_code'] == code for r in rows)
            assert len({r['call_id'] for r in rows}) == 1
            assert [r['attempt'] for r in rows] == list(range(1, retries + 1))
            assert all(r['status'] == 'failed' for r in rows)
            text_output = str(caught.value) + json.dumps(rows, default=str)
            assert 'PROVIDER_PRIVATE_SENTINEL' not in text_output and 'PRIVATE_PROMPT_SENTINEL' not in text_output
        finally:
            await runtime.close()
    run(check())


@pytest.mark.parametrize('engine', ['langgraph', 'agentscope'])
def test_malformed_structured_output_is_rejected_and_recorded(engine):
    async def check():
        def transport(request):
            response = mock_transport(request)
            body = response.json()
            body['choices'][0]['message']['tool_calls'][0]['function']['arguments'] = '{"material_id":"WRONG_ID","summary":"fixture"}'
            return httpx.Response(200, json=body)
        sink = MemoryRunStore()
        runtime = ModelRuntime(config(), RunRecorder(sink), transport=httpx.MockTransport(transport))
        try:
            with pytest.raises(RuntimeFailure, match='MODEL_OUTPUT_INVALID'):
                if engine == 'langgraph':
                    await runtime.langgraph_structured(RuntimeProbe, 'fixture', RunContext())
                else:
                    await runtime.agentscope_model(RunContext()).generate_structured_output([UserMsg('student', 'fixture')], RuntimeProbe)
            assert next(iter(sink.rows.values()))['status'] == 'failed'
        finally:
            await runtime.close()
    run(check())


def test_shared_tool_rejects_private_material_and_extra_arguments():
    async def check():
        sink = MemoryRunStore()
        case = TeachingCase.model_validate(read(ROOT / 'content/seed/cases/C001/public.json'))
        tool = public_material_tool(case, RunRecorder(sink))
        context = RunContext()
        assert await tool.langchain(context).ainvoke({'material_id': 'C001.M1', 'role': 'teacher'}) == 'TOOL_INVALID_INPUT'
        with pytest.raises(RuntimeFailure, match='TOOL_INVALID_INPUT'):
            await tool.invoke({'material_id': 'C001.M1', 'role': 'teacher'}, context)
        with pytest.raises(RuntimeFailure, match='TOOL_REFERENCE_NOT_ALLOWED'):
            await tool.invoke({'material_id': 'C001.prosecutor.note'}, context)
        result = await tool.agentscope(context)(material_id='C002.M1')
        assert result.state == ToolResultState.ERROR
        assert 'TOOL_REFERENCE_NOT_ALLOWED' in result.content[0].text
        assert [r['status'] for r in sink.rows.values()] == ['failed', 'failed', 'failed']
    run(check())


def test_timeout_and_cancellation_have_distinct_records():
    async def check():
        sink = MemoryRunStore()
        recorder = RunRecorder(sink)
        async def slow():
            await asyncio.sleep(2)
            return Outcome('fixture')
        with pytest.raises(RuntimeFailure, match='MODEL_TIMEOUT'):
            await recorder.run(context=RunContext(), engine='langgraph', kind='model', operation='fixture',
                inputs='private', action=slow, timeout=0.01)
        task = asyncio.create_task(recorder.run(context=RunContext(), engine='agentscope', kind='model',
            operation='fixture', inputs='private', action=slow))
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        rows = list(sink.rows.values())
        assert [(r['status'], r['error_code']) for r in rows] == [('failed', 'MODEL_TIMEOUT'), ('cancelled', 'RUN_CANCELLED')]
    run(check())


def test_audit_failure_prevents_provider_request():
    async def check():
        class BrokenStore(MemoryRunStore):
            async def start(self, fields):
                raise RuntimeError('DB_SECRET_SENTINEL')
        calls = []
        def transport(request):
            calls.append(True)
            return mock_transport(request)
        runtime = ModelRuntime(config(), RunRecorder(BrokenStore()), transport=httpx.MockTransport(transport))
        try:
            with pytest.raises(RuntimeFailure, match='RUN_RECORD_UNAVAILABLE'):
                await runtime.langgraph_chat('fixture', RunContext())
            assert calls == []
        finally:
            await runtime.close()
    run(check())


def test_agentscope_cancellation_is_not_reported_as_success():
    async def check():
        entered = asyncio.Event()
        async def transport(request):
            entered.set()
            await asyncio.sleep(5)
            return mock_transport(request)
        sink = MemoryRunStore()
        runtime = ModelRuntime(config(), RunRecorder(sink), transport=httpx.MockTransport(transport))
        try:
            task = asyncio.create_task(runtime.agentscope_model(RunContext())([UserMsg('student', 'fixture')]))
            await entered.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            row = next(iter(sink.rows.values()))
            assert row['status'] == 'cancelled' and row['error_code'] == 'RUN_CANCELLED'
        finally:
            await runtime.close()
    run(check())


def test_runtime_records_survive_failed_calls_and_enforce_trace_parent(database):
    connection, _ = database
    schema = connection.scalar(text('SELECT current_schema()'))
    connection.commit()
    settings = Settings()
    url = make_url(settings.database_url.get_secret_value()).update_query_dict({'options': f'-csearch_path={schema}'})
    settings = settings.model_copy(update={'database_url': SecretStr(url.render_as_string(hide_password=False))})

    async def check():
        db = Database(settings)
        recorder = RunRecorder(DatabaseRunStore(db))
        async def failed():
            raise RuntimeFailure('MODEL_AUTH_FAILED')
        async def success():
            return Outcome('PRIVATE_RESULT_SENTINEL', {'input_tokens': 1, 'secret': 'PRIVATE_SENTINEL'})
        context = RunContext()
        try:
            with pytest.raises(RuntimeFailure, match='MODEL_AUTH_FAILED'):
                await recorder.run(context=context, engine='langgraph', kind='model', operation='fixture', inputs='private', action=failed)
            await recorder.run(context=context, engine='langgraph', kind='model', operation='fixture', inputs='private', action=success)
        finally:
            await db.close()
    run(check())
    with Session(connection) as session:
        rows = session.scalars(select(RuntimeSpan).order_by(RuntimeSpan.started_at)).all()
        assert [r.status for r in rows] == ['failed', 'succeeded']
        assert rows[1].usage == {'input_tokens': 1}
        fields = {c.name: getattr(rows[1], c.name) for c in RuntimeSpan.__table__.columns}
        fields.update(id=uuid4(), trace_id=uuid4(), parent_id=rows[0].id)
    connection.commit()
    with pytest.raises(IntegrityError):
        with Session(connection) as session, session.begin():
            session.add(RuntimeSpan(**fields))
