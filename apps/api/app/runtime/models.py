"""Native clients keep each framework's protocol; requests share policy and auditing."""
import asyncio
import httpx
from pydantic import BaseModel

from agentscope.credential import OpenAICredential
from agentscope.model import OpenAIChatModel, FinishedReason
from agentscope.tool import ToolChoice
from langchain_openai import ChatOpenAI

from .config import ModelConfig, RuntimeFailure
from .records import Outcome, RunContext, RunRecorder


class AuditedAgentModel(OpenAIChatModel):
    def __init__(self, runtime, context):
        self.runtime = runtime
        self.run_context = context
        config = runtime.config
        super().__init__(credential=OpenAICredential(api_key=config.api_key.get_secret_value(), base_url=config.base_url),
            model=config.model, stream=False, max_retries=0,
            client_kwargs={'timeout': config.timeout_seconds, 'max_retries': 0, 'http_client': runtime.http})

    async def __call__(self, messages, tools=None, tool_choice=None, **kwargs):
        if kwargs.get('stream'):
            raise RuntimeFailure('MODEL_STREAM_NOT_ENABLED')

        async def action():
            response = await super(AuditedAgentModel, self).__call__(messages, tools, tool_choice, **kwargs)
            # AgentScope converts cancellation into INTERRUPTED; restore application semantics.
            if response.finished_reason == FinishedReason.INTERRUPTED:
                if asyncio.current_task().cancelling():
                    raise asyncio.CancelledError()
                raise RuntimeFailure('MODEL_INTERRUPTED')
            usage = response.usage
            return Outcome(response, {
                'input_tokens': getattr(usage, 'input_tokens', None),
                'output_tokens': getattr(usage, 'output_tokens', None),
                'total_tokens': getattr(usage, 'total_tokens', None),
            })

        return await self.runtime.recorder.run(context=self.run_context, engine='agentscope', kind='model',
            operation='chat', inputs={'messages': messages, 'tools': tools, 'options': kwargs},
            action=action, model=self.runtime.config.model, timeout=self.runtime.config.timeout_seconds,
            max_retries=self.runtime.config.max_retries)

    async def generate_structured_output(self, messages, structured_model, **kwargs):
        async def action():
            # Explicit tool mode avoids untracked automatic strategy fallbacks in the SDK.
            options = {'tool_choice': ToolChoice(mode='generate_structured_output'), **kwargs}
            response = await super(AuditedAgentModel, self).generate_structured_output(messages, structured_model, **options)
            if isinstance(structured_model, type) and issubclass(structured_model, BaseModel):
                structured_model.model_validate(response.content)
            return Outcome(response, {
                'input_tokens': getattr(response.usage, 'input_tokens', None),
                'output_tokens': getattr(response.usage, 'output_tokens', None),
            })
        schema = structured_model.model_json_schema() if isinstance(structured_model, type) else structured_model
        return await self.runtime.recorder.run(context=self.run_context, engine='agentscope', kind='model',
            operation='structured_output', inputs={'messages': messages, 'schema': schema}, action=action,
            model=self.runtime.config.model, timeout=self.runtime.config.timeout_seconds,
            max_retries=self.runtime.config.max_retries)


class ModelRuntime:
    def __init__(self, config: ModelConfig, recorder: RunRecorder, *, transport=None):
        self.config = config
        self.recorder = recorder
        self.http = httpx.AsyncClient(transport=transport, timeout=config.timeout_seconds, trust_env=config.trust_env)
        self._langchain = ChatOpenAI(model=config.model, base_url=config.base_url,
            api_key=config.api_key, timeout=config.timeout_seconds, max_retries=0,
            http_async_client=self.http, use_responses_api=False, http_socket_options=())

    async def langgraph_chat(self, messages, context: RunContext, *, tools=None):
        async def action():
            model = self._langchain.bind_tools(tools) if tools else self._langchain
            response = await model.ainvoke(messages)
            return Outcome(response, response.usage_metadata)
        return await self.recorder.run(context=context, engine='langgraph', kind='model', operation='chat',
            inputs=messages, action=action, model=self.config.model,
            timeout=self.config.timeout_seconds, max_retries=self.config.max_retries)

    async def langgraph_structured(self, schema: type[BaseModel], messages, context: RunContext):
        async def action():
            result = await self._langchain.with_structured_output(schema, method='function_calling', include_raw=True).ainvoke(messages)
            if result.get('parsing_error') or not isinstance(result.get('parsed'), schema):
                raise RuntimeFailure('MODEL_OUTPUT_INVALID')
            return Outcome(result['parsed'], result['raw'].usage_metadata)
        return await self.recorder.run(context=context, engine='langgraph', kind='model',
            operation='structured_output', inputs={'messages': messages, 'schema': schema.model_json_schema()},
            action=action, model=self.config.model, timeout=self.config.timeout_seconds,
            max_retries=self.config.max_retries)

    def agentscope_model(self, context: RunContext):
        return AuditedAgentModel(self, context)

    async def close(self):
        await self.http.aclose()
        self._langchain.root_client.close()
