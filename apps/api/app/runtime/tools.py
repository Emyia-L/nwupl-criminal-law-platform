"""One validated, audited read-only tool, exported into both native tool protocols."""
import json
from dataclasses import dataclass
from typing import Awaitable, Callable

from pydantic import BaseModel, ValidationError
from langchain_core.tools import StructuredTool
from agentscope.message import TextBlock, ToolResultState
from agentscope.permission import PermissionBehavior, PermissionDecision
from agentscope.tool import FunctionTool, ToolChunk

from contracts.models import Contract, Id, TeachingCase
from .config import RuntimeFailure
from .records import Outcome, RunContext, RunRecorder


@dataclass(frozen=True)
class SharedTool:
    name: str
    description: str
    schema: type[BaseModel]
    handler: Callable[[BaseModel], Awaitable[dict]]
    recorder: RunRecorder

    async def invoke(self, arguments, context: RunContext, engine='shared'):
        async def action():
            try:
                validated = self.schema.model_validate(arguments)
            except ValidationError:
                raise RuntimeFailure('TOOL_INVALID_INPUT') from None
            return Outcome(await self.handler(validated))
        return await self.recorder.run(context=context, engine=engine, kind='tool',
            operation=self.name, inputs=arguments, action=action, timeout=10)

    def langchain(self, context):
        async def call(**kwargs):
            return await self.invoke(kwargs, context, 'langgraph')
        return StructuredTool.from_function(coroutine=call, name=self.name,
            description=self.description, args_schema=self.schema,
            handle_validation_error='TOOL_INVALID_INPUT')

    def agentscope(self, context):
        async def call(**kwargs):
            try:
                result = await self.invoke(kwargs, context, 'agentscope')
                return ToolChunk(content=[TextBlock(text=json.dumps(result, ensure_ascii=False))], state=ToolResultState.SUCCESS)
            except RuntimeFailure as exc:
                if exc.code == 'RUN_RECORD_UNAVAILABLE':
                    raise
                return ToolChunk(content=[TextBlock(text=json.dumps({'error_code': exc.code}))], state=ToolResultState.ERROR)
        return FunctionTool(call, name=self.name, description=self.description, input_schema=self.schema,
            is_read_only=True, permission=PermissionDecision(behavior=PermissionBehavior.ALLOW,
                message='Read only materials authorized by the application'))


class LookupPublicMaterial(Contract):
    material_id: Id


def public_material_tool(case: TeachingCase, recorder: RunRecorder):
    # Copy a public-only projection at creation. A model cannot change the case or role scope.
    materials = {m.id: m.model_dump(mode='json') for m in case.materials}

    async def lookup(arguments):
        if arguments.material_id not in materials:
            raise RuntimeFailure('TOOL_REFERENCE_NOT_ALLOWED')
        return dict(case=case.ref.model_dump(mode='json'), material=materials[arguments.material_id])

    return SharedTool(name='lookup_public_material',
        description='按材料编号读取应用已选择案例的公开教学材料，不能读取其他案例、角色私有材料或教师答案。',
        schema=LookupPublicMaterial, handler=lookup, recorder=recorder)


def authorized_trial_material_tool(service, user_id, trial_id, recorder):
    """The application binds actor and trial; permissions are re-read for every invocation."""
    from ..errors import ApiFailure

    async def lookup(arguments):
        try:
            material = await service.trial_material(user_id, trial_id, arguments.material_id)
        except ApiFailure as exc:
            if exc.status in {401, 403, 404}:
                raise RuntimeFailure('TOOL_REFERENCE_NOT_ALLOWED') from None
            raise RuntimeFailure('TOOL_FAILED') from None
        return {'material': material.model_dump(mode='json')}

    return SharedTool(name='lookup_trial_material',
        description='读取服务端绑定训练和席位允许的材料；不接受用户、角色或评价者身份参数。',
        schema=LookupPublicMaterial, handler=lookup, recorder=recorder)
