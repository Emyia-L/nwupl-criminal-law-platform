"""Lightweight floating Q&A sub-agent for structured criminal law concept explanations."""
from __future__ import annotations

import logging
from typing import Literal
import httpx
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from .auth import DatabaseAccess

log = logging.getLogger(__name__)

router = APIRouter(prefix='/api/v1/assistant', tags=['assistant'])

# Pure criminal-law concept Q&A prompt (no platform-specific navigation context injected yet)
ASSISTANT_SYSTEM_PROMPT = """你是一位专业、严谨的中国刑法学概念问答助手，专注于准确解答刑法总论与分论中的核心概念、犯罪构成要件、相近罪名界分与典型法律原理。

【输出格式规范】
1. 采用清晰的 Markdown 结构化排版，禁止把多层要点堆砌成一整段仅靠逗号或分号分隔的长文本；
2. 先用 1-2 句简明给出核心定义或结论；
3. 展开要点时使用小标题（###）或无序/有序列表（- / 1.），每条聚焦一个要点；
4. 关键法律术语、法条编号或核心要件用 **加粗** 标出；
5. 语言准确、克制、易读，结尾可附简短的实务辨析提示。
"""


class ChatTurn(BaseModel):
    role: Literal['user', 'assistant']
    content: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=12)


def _is_configured(request: Request) -> bool:
    settings = request.app.state.settings
    return bool(settings.assistant_api_base_url and settings.assistant_api_key and settings.assistant_model)


@router.get('/status')
async def status(request: Request, _access: DatabaseAccess):
    return {'configured': _is_configured(request)}


@router.post('/chat')
async def chat(body: ChatRequest, request: Request, _access: DatabaseAccess):
    settings = request.app.state.settings
    if not _is_configured(request):
        return {
            'reply': '### 模型尚未配置\n\n当前问答助手的外部模型 API 与 URL 尚未填入，请配置 `ASSISTANT_API_BASE_URL`、`ASSISTANT_API_KEY` 与 `ASSISTANT_MODEL` 后即可使用。',
            'configured': False,
        }

    base_url = settings.assistant_api_base_url.strip().rstrip('/')
    if base_url.endswith('/chat/completions'):
        endpoint = base_url
    elif base_url.endswith('/v1'):
        endpoint = f'{base_url}/chat/completions'
    else:
        endpoint = f'{base_url}/v1/chat/completions'

    messages = [{'role': 'system', 'content': ASSISTANT_SYSTEM_PROMPT}]
    for turn in body.history[-6:]:
        messages.append({'role': turn.role, 'content': turn.content})
    messages.append({'role': 'user', 'content': body.message})

    try:
        async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds, trust_env=settings.llm_trust_env) as client:
            resp = await client.post(
                endpoint,
                headers={
                    'Authorization': f'Bearer {settings.assistant_api_key.get_secret_value()}',
                    'Content-Type': 'application/json',
                },
                json={
                    'model': settings.assistant_model,
                    'messages': messages,
                    'temperature': 0.3,
                },
            )
            resp.raise_for_status()
            payload = resp.json()
            reply = payload['choices'][0]['message']['content'].strip()
            return {'reply': reply, 'configured': True}
    except Exception as exc:
        log.warning('Assistant chat call failed: type=%s', type(exc).__name__)
        return {
            'reply': '问答模型服务暂时无法响应，请稍后重试。',
            'configured': True,
        }
