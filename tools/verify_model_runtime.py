"""T008 integration probe. HTTP mock is explicit; --live uses the configured provider."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
import logging
import sys
from uuid import uuid4
from typing import Literal, TypedDict

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select
from agentscope.agent import Agent, InjectionConfig, ReActConfig
from agentscope.message import UserMsg
from agentscope.tool import Toolkit
from langgraph.graph import StateGraph, START, END

from apps.api.app.settings import ROOT, Settings
from apps.api.app.database import Database
from apps.api.app.runtime.config import ModelConfig, RuntimeFailure
from apps.api.app.runtime.models import ModelRuntime
from apps.api.app.runtime.records import DatabaseRunStore, RunRecorder, RunContext
from apps.api.app.runtime.tools import public_material_tool
from apps.api.app.storage.models import RuntimeSpan
from apps.api.app.storage.seed import read
from contracts.models import TeachingCase, VersionRef, Role


class RuntimeProbe(BaseModel):
    material_id: Literal['C001.M1']
    summary: str = Field(min_length=1, max_length=1000)


class ProbeState(TypedDict, total=False):
    material: dict
    result: dict


def mock_transport(request):
    """Only exercises real client serialization and framework execution, no intelligence."""
    body = json.loads(request.content)
    tools = {t['function']['name']: t for t in body.get('tools', [])}
    has_result = any(m['role'] == 'tool' for m in body['messages'])
    if 'lookup_public_material' in tools and not has_result:
        name, arguments = 'lookup_public_material', {'material_id': 'C001.M1'}
    elif tools:
        name = next(n for n in tools if n != 'lookup_public_material')
        arguments = {'material_id': 'C001.M1', 'summary': '离线模拟响应：公开材料需要核对。'}
    else:
        name = None
    message = {'role': 'assistant', 'content': '离线模拟响应：只使用公开材料。'}
    if name:
        message.update(content=None, tool_calls=[dict(id='call_' + uuid4().hex, type='function',
            function=dict(name=name, arguments=json.dumps(arguments, ensure_ascii=False)))])
    return httpx.Response(200, json=dict(id='mock_completion', object='chat.completion', created=1,
        model=body['model'], choices=[dict(index=0, message=message, finish_reason='tool_calls' if name else 'stop')],
        usage=dict(prompt_tokens=10, completion_tokens=5, total_tokens=15)))


async def exercise(runtime, recorder, context):
    case = TeachingCase.model_validate(read(ROOT / 'content/seed/cases/C001/public.json'))
    tool = public_material_tool(case, recorder)
    async def graph_flow(child):
        native_tool = tool.langchain(child)

        async def material_node(state):
            return {'material': await native_tool.ainvoke({'material_id': 'C001.M1'})}

        async def analyze_node(state):
            result = await runtime.langgraph_structured(RuntimeProbe,
                '这是接口验证，不作法律结论。根据公开材料返回material_id=C001.M1及一句中文summary：'
                + json.dumps(state['material'], ensure_ascii=False), child)
            return {'result': result.model_dump()}

        graph = StateGraph(ProbeState)
        graph.add_node('read_material', material_node)
        graph.add_node('summarize', analyze_node)
        graph.add_edge(START, 'read_material')
        graph.add_edge('read_material', 'summarize')
        graph.add_edge('summarize', END)
        result = await graph.compile().ainvoke({})
        return RuntimeProbe.model_validate(result['result'])

    await recorder.workflow(context=context, engine='langgraph', operation='integration_probe',
        inputs={'case': 'C001', 'version': 1}, action=graph_flow)

    async def agent_flow(child):
        toolkit = Toolkit()
        await toolkit.add_tool(tool.agentscope(child))
        model = runtime.agentscope_model(child)
        agent = Agent(name='runtime_probe', system_prompt=(
            '你是合成教学材料接口测试角色。必须先调用lookup_public_material读取C001.M1；'
            '然后只输出material_id=C001.M1和中文summary，不作法律结论。'), model=model, toolkit=toolkit,
            injection_config=InjectionConfig(inject_runtime_state=False), react_config=ReActConfig(max_iters=4))
        reply = await agent.reply(UserMsg('student', '请先读取C001.M1，再返回要求的结构。'), structured_schema=RuntimeProbe)
        result = RuntimeProbe.model_validate(reply.structured_output)
        # This native path bypasses __call__ internally; exercise its separate audit wrapper too.
        direct = await model.generate_structured_output([UserMsg('student',
            '仅验证格式，返回material_id=C001.M1和summary=中文接口验证。')], RuntimeProbe)
        RuntimeProbe.model_validate(direct.content)
        return result

    await recorder.workflow(context=context.model_copy(update={'role': Role.PROSECUTOR}),
        engine='agentscope', operation='integration_probe', inputs={'case': 'C001', 'version': 1}, action=agent_flow)
    return {'langgraph_real_graph': True, 'langgraph_structured_output': True,
        'agentscope_real_agent': True, 'agentscope_structured_output': True,
        'agentscope_direct_structured_audited': True}


async def verify(live=False):
    settings = Settings()
    database = Database(settings)
    recorder = RunRecorder(DatabaseRunStore(database))
    context = RunContext(owner_id='student-1', input_versions=(VersionRef(id='C001', version=1),))
    report = dict(task='T008', checked_at=datetime.now(timezone.utc).isoformat(),
        mode='live' if live else 'offline_http_mock', trace_id=str(context.trace_id))
    runtime = None
    try:
        config = ModelConfig.from_settings(settings) if live else ModelConfig(
            api_key='offline-placeholder', base_url='https://mock.invalid/v1', model='offline-http-mock')
        runtime = ModelRuntime(config, recorder, transport=None if live else httpx.MockTransport(mock_transport))
        checks = await exercise(runtime, recorder, context)
        async with database.transaction() as session:
            rows = (await session.scalars(select(RuntimeSpan).where(RuntimeSpan.trace_id == context.trace_id))).all()
            checks.update(
                all_calls_persisted=bool(rows) and all(r.status == 'succeeded' for r in rows),
                both_shared_tool_adapters_executed=all(any(r.engine == engine and r.kind == 'tool' for r in rows)
                    for engine in ['langgraph', 'agentscope']),
                version_and_request_context_preserved=all(r.request_id == context.request_id
                    and r.input_versions == [{'id': 'C001', 'version': 1}] for r in rows),
                direct_structured_call_recorded=any(r.engine == 'agentscope' and r.operation == 'structured_output' for r in rows),
                workflow_parents_recorded=all(r.parent_id is not None for r in rows if r.kind != 'workflow')
                    and sum(r.kind == 'workflow' for r in rows) == 2,
            )
            report.update(span_count=len(rows), engines=sorted(set(r.engine for r in rows)),
                token_usage_recorded=any(bool(r.usage) for r in rows))
        report.update(status='passed' if all(checks.values()) else 'failed', checks=checks, model=config.model)
    except RuntimeFailure as exc:
        report.update(status='blocked' if exc.code == 'MODEL_NOT_CONFIGURED' else 'failed', error_code=exc.code)
    except Exception as exc:
        report.update(status='failed', error_type=type(exc).__name__)
    finally:
        if runtime:
            await runtime.close()
        await database.close()
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true')
    args = parser.parse_args()
    # Avoid framework prompt/body debug logs; reports contain only checks and metadata.
    logging.getLogger('httpx').setLevel(logging.WARNING)
    loop_factory = asyncio.SelectorEventLoop if sys.platform == 'win32' else asyncio.new_event_loop
    with asyncio.Runner(loop_factory=loop_factory) as runner:
        report = runner.run(verify(args.live))
    path = ROOT / 'docs/validation' / ('T008-live.json' if args.live else 'T008-offline.json')
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
