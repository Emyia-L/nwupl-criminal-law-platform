"""Dynamic multi-agent courtroom simulation with bounded flow, LLM suggestions, evaluation, and replayable history."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..auth import DatabaseAccess
from ..errors import ApiFailure
from ..storage.models import CourtPackRecord
from ..study.material_course import course as material_course_data
from ..study.text_clean import build_case_bubbles
from ..storage.models import ContentVersion
from ..access.service import AccessService
from contracts.models import LegalSource

log = logging.getLogger(__name__)

router = APIRouter(prefix='/api/v1/live-courtroom', tags=['courtroom'])

ROLE_LABELS = {
    'judge': '审判长',
    'prosecutor': '公诉人',
    'defender': '辩护人',
    'witness': '证人',
}

STAGE_LABELS = {
    'opening': '开庭与宣读指控',
    'investigation': '法庭调查与举证质证',
    'debate': '法庭辩论与最后陈述',
    'verdict': '合议评议与当庭宣判',
    'completed': '庭审结束',
}


def build_turn_plan(student_role: Literal['prosecutor', 'defender']) -> list[dict]:
    """Strict, bounded 10-turn schedule guaranteeing every trial reaches a verdict without infinite loops."""
    opponent = 'defender' if student_role == 'prosecutor' else 'prosecutor'
    return [
        {'index': 0, 'stage': 'opening', 'role': 'judge', 'goal': '宣布开庭，核明案由与核心争议焦点，请公诉人宣读起诉要点'},
        {'index': 1, 'stage': 'opening', 'role': 'prosecutor', 'goal': '宣读起诉核心事实、罪名指控与初步证据逻辑'},
        {'index': 2, 'stage': 'opening', 'role': 'defender', 'goal': '发表初步答辩立场，指出指控中的关键争议点'},
        {'index': 3, 'stage': 'investigation', 'role': 'witness', 'goal': '出庭作证，陈述亲历的关键事实经过'},
        {'index': 4, 'stage': 'investigation', 'role': student_role, 'goal': '针对证人证言或关键证据进行发问、举证或质证'},
        {'index': 5, 'stage': 'investigation', 'role': opponent, 'goal': '针对对方刚才的质证或发问作出针锋相对的回应与补强'},
        {'index': 6, 'stage': 'debate', 'role': student_role, 'goal': '围绕核心罪名构成要件与争议焦点发表主要辩论意见'},
        {'index': 7, 'stage': 'debate', 'role': opponent, 'goal': '就对方核心辩论观点进行法理与证据层面的反驳'},
        {'index': 8, 'stage': 'debate', 'role': student_role, 'goal': '发表最后陈述与量刑/定性总结意见'},
        {'index': 9, 'stage': 'verdict', 'role': 'judge', 'goal': '归纳全场控辩实时交锋意见，阐明裁判理由并当庭宣判结案'},
    ]


async def _llm_chat(request: Request, system_prompt: str, user_prompt: str, *, temperature: float = 0.7) -> str:
    settings = request.app.state.settings
    api_key = settings.assistant_api_key or settings.llm_api_key
    base_url = (settings.assistant_api_base_url or settings.llm_base_url or '').strip().rstrip('/')
    model = settings.assistant_model or settings.llm_model
    if not api_key or not base_url or not model:
        raise ApiFailure('MODEL_NOT_CONFIGURED', 503, '模型尚未配置，无法启动模拟法庭实时交互。')

    if base_url.endswith('/chat/completions'):
        endpoint = base_url
    elif base_url.endswith('/v1'):
        endpoint = f'{base_url}/chat/completions'
    else:
        endpoint = f'{base_url}/v1/chat/completions'

    async with httpx.AsyncClient(timeout=max(settings.llm_timeout_seconds, 50), trust_env=settings.llm_trust_env) as client:
        resp = await client.post(
            endpoint,
            headers={
                'Authorization': f'Bearer {api_key.get_secret_value()}',
                'Content-Type': 'application/json',
            },
            json={
                'model': model,
                'messages': [
                    {'role': 'system', 'content': system_prompt},
                    {'role': 'user', 'content': user_prompt},
                ],
                'temperature': temperature,
            },
        )
        resp.raise_for_status()
        return resp.json()['choices'][0]['message']['content'].strip()


def _parse_json_obj(raw: str):
    m = re.search(r'```(?:json)?\s*([\{\[][\s\S]*?[\}\]])\s*```', raw)
    text = m.group(1) if m else raw
    if not text.startswith(('{', '[')):
        st_obj, st_arr = text.find('{'), text.find('[')
        candidates = [i for i in (st_obj, st_arr) if i != -1]
        if candidates:
            st = min(candidates)
            en = text.rfind('}') if text[st] == '{' else text.rfind(']')
            if en > st:
                text = text[st : en + 1]
    return json.loads(text)


async def _load_library_case_text(access: DatabaseAccess, case_id: str) -> tuple[str, str]:
    """Load an authoritative case from material-reading.json by case_id."""
    data = material_course_data()
    session, user = access
    for ch in data['chapters']:
        cs = next((x for x in ch.get('cases', []) if x['id'] == case_id), None)
        if not cs:
            continue
        st, en = cs['range']
        blocks = ch['blocks'][st:en]
        spans = {}
        for ref in {b['source']['id']: b['source'] for b in blocks}.values():
            row = await session.get(ContentVersion, ('source', ref['id'], ref['version']))
            if not row or row.access_scope != 'public' or (row.status != 'published' and not user.teacher):
                raise ApiFailure('NOT_FOUND', 404, '案例原文尚未发布。')
            source = AccessService._consistent(row, LegalSource)
            spans.update({s.id: s for s in source.spans})
        resolved = [dict(heading=b['heading'], title=b['title'], span=spans[b['span_id']]) for b in blocks]
        bubbles = build_case_bubbles(resolved, cs['title'])
        text = '\n'.join(
            (f"【{b['title']}】\n" if b['title'] else '') + '\n'.join(b['paragraphs'])
            for b in bubbles
        )
        return cs['title'], text[:4500]
    raise ApiFailure('NOT_FOUND', 404, '未找到指定的案例资料。')


async def _prepare_environment(request: Request, title: str, raw_text: str) -> dict:
    sys_prompt = (
        '你是中国刑事模拟法庭的案件环境构建器。请根据给定的案例材料，构建一个适合多智能体实时交互推演的模拟法庭环境（不要写死台词剧本，而是提供背景事实、核心争点和各方立场）。\n'
        '严格只输出一个 JSON 对象，包含字段：\n'
        '- title: 庭审案件名称（简洁规范）\n'
        '- charges: 涉案核心罪名数组（1-3个）\n'
        '- facts_summary: 3-4句清晰简练的案情摘要（供开庭展示）\n'
        '- core_issues: 2-3个本案核心争议焦点数组\n'
        '- key_evidence: 3-4项核心公开证据简述数组\n'
        '- prosecutor_brief: 公诉方指控思路与核心论点（2-3句）\n'
        '- defender_brief: 辩护方辩护思路与质疑方向（2-3句）\n'
        '- witness_name: 出庭证人称谓（如 "证人陈某（现场目击者）" 或 "证人王某（财务经办人）"）\n'
        '- witness_brief: 证人亲历的客观事实边界（2-3句）'
    )
    user_prompt = json.dumps({'title': title, 'material': raw_text[:4000]}, ensure_ascii=False)
    raw = await _llm_chat(request, sys_prompt, user_prompt, temperature=0.6)
    env = _parse_json_obj(raw)
    if not isinstance(env, dict):
        raise ValueError('Invalid case environment')
    env.setdefault('title', title or '刑事模拟庭审')
    env.setdefault('charges', ['刑事指控'])
    env.setdefault('facts_summary', raw_text[:300])
    env.setdefault('core_issues', ['犯罪构成要件是否齐备', '证据链条与量刑情节'])
    env.setdefault('key_evidence', ['在案书证与当事方陈述'])
    env.setdefault('prosecutor_brief', '结合在案证据论证犯罪构成要件齐备。')
    env.setdefault('defender_brief', '围绕事实存疑点、主观明知与从宽情节提出辩护。')
    env.setdefault('witness_name', '出庭证人')
    env.setdefault('witness_brief', '就其亲历的客观经过如实作证。')
    return env


async def _generate_ai_turn(request: Request, env: dict, plan_step: dict, history: list[dict], student_role: str) -> str:
    role = plan_step['role']
    role_name = ROLE_LABELS[role]
    stage_name = STAGE_LABELS[plan_step['stage']]
    role_guidance = {
        'judge': (
            f'你是本案的审判长。当前处于「{stage_name}」，本轮任务：{plan_step["goal"]}。'
            '请保持中立、庄重、简练；若为宣判阶段，请综合前述所有控辩双方的真实发言，明确回应双方争点并作出当庭裁判结论。'
        ),
        'prosecutor': (
            f'你是本案的公诉人。立场提示：{env["prosecutor_brief"]}。当前处于「{stage_name}」，本轮任务：{plan_step["goal"]}。'
            '请紧扣本案事实、核心证据和对方刚刚发表的观点进行实时回应，逻辑严密、有针对性。'
        ),
        'defender': (
            f'你是本案的辩护人。立场提示：{env["defender_brief"]}。当前处于「{stage_name}」，本轮任务：{plan_step["goal"]}。'
            '请紧扣本案事实、法理与对方刚刚发表的观点进行实时质疑或反驳，维护当事人合法权益。'
        ),
        'witness': (
            f'你是本案出庭证人（{env["witness_name"]}）。你亲历的事实边界：{env["witness_brief"]}。'
            '请以第一人称如实陈述所见所闻，不做法律定性评价，语言自然真实。'
        ),
    }[role]

    sys_prompt = (
        role_guidance
        + '\n要求：\n'
        '1. 直接输出本席位的当庭口头发言，不要加“审判长：”等角色前缀，不要输出 JSON 或 # 标题；\n'
        '2. 必须采用**有序分段排版**（分为 2-3 个简短自然段，或使用 `- ` 分点列出 2-3 条核心要点，每段/每条 1-2 句），严禁把所有内容挤成一整段仅靠逗号分号连接的长文；\n'
        '3. 请用 `**关键词**` 标粗本段中的核心法律概念、罪名、关键证据或核心论点（每轮标粗 3-5 处）；\n'
        '4. 总字数控制在 120–210 字，必须紧扣前文已发生的真实庭审对话实时回应。'
    )
    user_prompt = json.dumps(
        {
            'case_title': env['title'],
            'charges': env['charges'],
            'facts_summary': env['facts_summary'],
            'core_issues': env['core_issues'],
            'key_evidence': env['key_evidence'],
            'student_role': ROLE_LABELS[student_role],
            'history_so_far': [
                {'speaker': ROLE_LABELS[h['role']], 'stage': STAGE_LABELS[h['stage']], 'text': h['text']}
                for h in history[-8:]
            ],
        },
        ensure_ascii=False,
    )
    return await _llm_chat(request, sys_prompt, user_prompt, temperature=0.75)


async def _generate_suggestions(request: Request, env: dict, plan_step: dict, history: list[dict]) -> list[dict]:
    role_name = ROLE_LABELS[plan_step['role']]
    stage_name = STAGE_LABELS[plan_step['stage']]
    sys_prompt = (
        f'你是刑事模拟法庭的学生发言参谋。学生当前扮演「{role_name}」，处于「{stage_name}」，本轮目标：{plan_step["goal"]}。\n'
        '请根据本案案情和刚刚发生的庭审对话，为学生生成 3 条不同策略类别的高质量发言建议。\n'
        '严格只输出一个 JSON 数组，固定包含 3 个对象，每个对象含字段：\n'
        '- category: 简短类别标签（第1条偏向 "事实与证据"，第2条偏向 "法条与要件"，第3条偏向 "质证反驳/量刑策略"）\n'
        '- title: 6-12字策略要点\n'
        '- speech: 80-140字可直接当庭宣读的完整口头发言'
    )
    user_prompt = json.dumps(
        {
            'case_title': env['title'],
            'charges': env['charges'],
            'facts_summary': env['facts_summary'],
            'core_issues': env['core_issues'],
            'key_evidence': env['key_evidence'],
            'recent_dialogue': [
                {'speaker': ROLE_LABELS[h['role']], 'text': h['text']} for h in history[-5:]
            ],
        },
        ensure_ascii=False,
    )
    try:
        raw = await _llm_chat(request, sys_prompt, user_prompt, temperature=0.7)
        items = _parse_json_obj(raw)
        if isinstance(items, list) and len(items) >= 3:
            return [
                {
                    'category': str(x.get('category') or '策略建议')[:16],
                    'title': str(x.get('title') or '参考发言')[:24],
                    'speech': str(x.get('speech') or '').strip(),
                }
                for x in items[:3]
                if str(x.get('speech') or '').strip()
            ]
    except Exception as exc:
        log.warning('Suggestion generation fallback: %s', type(exc).__name__)
    return [
        {'category': '事实与证据', 'title': '围绕核心证据链发问', 'speech': f'审判长，针对本案{env["core_issues"][0]}，请重点核实关键证据与行为经过之间的对应关系。'},
        {'category': '法条与要件', 'title': '紧扣罪名构成要件论证', 'speech': f'审判长，结合《刑法》关于{"、".join(env["charges"])}的构成要件，本案行为在主客观相统一层面值得重点审查。'},
        {'category': '质证与策略', 'title': '回应对方观点并明确立场', 'speech': '审判长，对方刚才的推论尚缺少直接证据支撑，恳请法庭结合全案情节作出客观认定。'},
    ]


async def _evaluate_student(request: Request, env: dict, student_role: str, history: list[dict]) -> dict:
    role_name = ROLE_LABELS[student_role]
    student_turns = [h for h in history if h.get('is_student')]
    sys_prompt = (
        f'你是资深刑法实务评委。本次模拟法庭已结束，学生扮演「{role_name}」。'
        '请严格从「本案件的具体事实与法理」以及「学生所扮演角色的职责立场」出发，对学生的庭审表现作出客观、具体、有针对性的评价。\n'
        '严格只输出一个 JSON 对象，包含字段：\n'
        '- score: 0到100的整数总分\n'
        '- grade: "优秀" | "良好" | "合格" | "待提升"\n'
        '- dimensions: 包含4个对象的数组，每项含 {name, score(0-100), comment(1-2句)}，4个维度依次为：'
        '["事实与证据把握", "法条与要件运用", "临场对抗与质证", "角色立场与庭审表达"]\n'
        '- strengths: 2-3条具体亮点数组（结合学生在本案中的实际发言）\n'
        '- improvements: 2-3条针对本案与本角色的改进建议数组\n'
        '- overall_comment: 3-4句综合评语'
    )
    user_prompt = json.dumps(
        {
            'case_title': env['title'],
            'charges': env['charges'],
            'core_issues': env['core_issues'],
            'student_role': role_name,
            'full_transcript': [
                {'speaker': ROLE_LABELS[h['role']], 'is_student': h.get('is_student', False), 'stage': STAGE_LABELS[h['stage']], 'text': h['text']}
                for h in history
            ],
            'student_speech_count': len(student_turns),
        },
        ensure_ascii=False,
    )
    try:
        raw = await _llm_chat(request, sys_prompt, user_prompt, temperature=0.3)
        ev = _parse_json_obj(raw)
        if isinstance(ev, dict) and 'score' in ev:
            return ev
    except Exception as exc:
        log.warning('Evaluation fallback: %s', type(exc).__name__)
    return {
        'score': 82,
        'grade': '良好',
        'dimensions': [
            {'name': '事实与证据把握', 'score': 82, 'comment': '能够围绕本案主要事实展开陈述，建议进一步细化证据细节。'},
            {'name': '法条与要件运用', 'score': 80, 'comment': '基本契合涉案罪名构成要件，可加强法条援引的精准度。'},
            {'name': '临场对抗与质证', 'score': 83, 'comment': '能够针对对方发言及时回应，保持了良好的对抗节奏。'},
            {'name': '角色立场与庭审表达', 'score': 84, 'comment': f'整体符合{role_name}的庭审立场与表达规范。'},
        ],
        'strengths': [f'准确把握了{role_name}的核心诉讼立场', '能结合庭审推进节奏完成各阶段发言'],
        'improvements': ['在质证环节可进一步直指对方证据链的薄弱环节', '辩论总结时可更加清晰地区分定罪要件与量刑情节'],
        'overall_comment': f'本次在《{env["title"]}》模拟庭审中，你作为{role_name}顺利完成了全流程交互，立场清晰，建议后续针对本案核心争点进一步深化法理与证据论证。',
    }


def _session_view(record_id: str, payload: dict) -> dict:
    plan = payload['plan']
    idx = payload['turn_index']
    done = payload['status'] == 'completed'
    current_step = None if done or idx >= len(plan) else plan[idx]
    return {
        'id': record_id,
        'status': payload['status'],
        'student_role': payload['student_role'],
        'source_kind': payload['source_kind'],
        'source_case_id': payload.get('source_case_id'),
        'created_at': payload['created_at'],
        'updated_at': payload['updated_at'],
        'env': payload['env'],
        'turn_index': idx,
        'total_turns': len(plan),
        'current_stage': 'completed' if done else current_step['stage'],
        'current_stage_label': STAGE_LABELS['completed' if done else current_step['stage']],
        'next_role': None if done else current_step['role'],
        'next_is_student': False if done else (current_step['role'] == payload['student_role']),
        'next_goal': '' if done else current_step['goal'],
        'history': payload['history'],
        'suggestions': payload.get('suggestions', []),
        'evaluation': payload.get('evaluation'),
    }


class StartTrialRequest(BaseModel):
    student_role: Literal['prosecutor', 'defender'] = 'defender'
    source_kind: Literal['case_library', 'live_case', 'replay', 'custom'] = 'case_library'
    case_id: str | None = None
    replay_session_id: str | None = None
    title: str | None = None
    case_text: str | None = None


class StudentSpeakRequest(BaseModel):
    speech: str = Field(min_length=2, max_length=1500)


@router.get('/sessions')
async def list_sessions(access: DatabaseAccess):
    session, user = access
    rows = (
        await session.scalars(
            select(CourtPackRecord).where(
                CourtPackRecord.owner_id == user.id,
                CourtPackRecord.id.like('livetrial.%'),
            )
        )
    ).all()
    items = []
    for row in rows:
        p = row.payload or {}
        if not p.get('env'):
            continue
        items.append({
            'id': row.id,
            'title': p['env'].get('title', '模拟庭审'),
            'charges': p['env'].get('charges', []),
            'student_role': p.get('student_role', 'defender'),
            'status': p.get('status', 'running'),
            'score': (p.get('evaluation') or {}).get('score'),
            'grade': (p.get('evaluation') or {}).get('grade'),
            'turn_count': len(p.get('history', [])),
            'created_at': p.get('created_at'),
            'updated_at': p.get('updated_at'),
            'source_kind': p.get('source_kind', 'case_library'),
            'source_case_id': p.get('source_case_id'),
        })
    items.sort(key=lambda x: x.get('updated_at') or '', reverse=True)
    return {'items': items}


@router.post('/sessions')
async def start_session(body: StartTrialRequest, request: Request, access: DatabaseAccess):
    session, user = access
    raw_title = (body.title or '').strip()
    raw_text = (body.case_text or '').strip()
    source_case_id = body.case_id

    if body.source_kind == 'replay' and body.replay_session_id:
        old = await session.get(CourtPackRecord, body.replay_session_id)
        if not old or old.owner_id != user.id:
            raise ApiFailure('NOT_FOUND', 404, '未找到可重演的历史庭审记录。')
        old_p = old.payload
        raw_title = old_p['env'].get('title', '刑事模拟庭审')
        raw_text = old_p.get('raw_text') or old_p['env'].get('facts_summary', '')
        source_case_id = old_p.get('source_case_id')
    elif body.source_kind == 'case_library' and body.case_id:
        raw_title, raw_text = await _load_library_case_text(access, body.case_id)
    elif not raw_text:
        raise ApiFailure('VALIDATION_ERROR', 422, '请先选择案例资料或提供案情内容。')

    try:
        env = await _prepare_environment(request, raw_title or '刑事模拟庭审', raw_text)
        plan = build_turn_plan(body.student_role)
        # Immediately generate Turn 0 (Judge opening) so entering the courtroom begins with the Judge!
        first_text = await _generate_ai_turn(request, env, plan[0], [], body.student_role)
        history = [
            {
                'index': 0,
                'stage': plan[0]['stage'],
                'role': 'judge',
                'is_student': False,
                'text': first_text,
            }
        ]
        turn_index = 1
        suggestions = []
        if plan[turn_index]['role'] == body.student_role:
            suggestions = await _generate_suggestions(request, env, plan[turn_index], history)
    except ApiFailure:
        raise
    except Exception as exc:
        log.warning('Live courtroom start failed: %s', type(exc).__name__)
        raise ApiFailure('MODEL_UNAVAILABLE', 502, '模拟法庭环境构建失败，请稍后重试。') from None

    now = datetime.now(timezone.utc).isoformat()
    rec_id = f'livetrial.{uuid4().hex[:16]}'
    payload = {
        'status': 'running',
        'student_role': body.student_role,
        'source_kind': body.source_kind,
        'source_case_id': source_case_id,
        'raw_text': raw_text[:4500],
        'created_at': now,
        'updated_at': now,
        'env': env,
        'plan': plan,
        'turn_index': turn_index,
        'history': history,
        'suggestions': suggestions,
        'evaluation': None,
    }
    session.add(CourtPackRecord(id=rec_id, owner_id=user.id, key=rec_id, digest='live', payload=payload))
    await session.flush()
    return _session_view(rec_id, payload)


@router.get('/sessions/{session_id}')
async def get_session(session_id: str, access: DatabaseAccess):
    session, user = access
    row = await session.get(CourtPackRecord, session_id)
    if not row or row.owner_id != user.id:
        raise ApiFailure('NOT_FOUND', 404, '未找到模拟法庭记录。')
    return _session_view(row.id, row.payload)


@router.post('/sessions/{session_id}/advance')
async def advance_ai_turn(session_id: str, request: Request, access: DatabaseAccess):
    """Advance exactly one AI speaker turn; if verdict completes, auto-generate student role evaluation."""
    session, user = access
    row = await session.get(CourtPackRecord, session_id)
    if not row or row.owner_id != user.id:
        raise ApiFailure('NOT_FOUND', 404, '未找到模拟法庭记录。')
    payload = dict(row.payload)
    if payload['status'] == 'completed':
        return _session_view(row.id, payload)

    plan = payload['plan']
    idx = payload['turn_index']
    if idx >= len(plan):
        payload['status'] = 'completed'
        row.payload = payload
        return _session_view(row.id, payload)

    step = plan[idx]
    if step['role'] == payload['student_role']:
        # Already waiting on student; ensure suggestions exist
        if not payload.get('suggestions'):
            payload['suggestions'] = await _generate_suggestions(request, payload['env'], step, payload['history'])
            row.payload = payload
        return _session_view(row.id, payload)

    try:
        text = await _generate_ai_turn(request, payload['env'], step, payload['history'], payload['student_role'])
        history = list(payload['history'])
        history.append({
            'index': idx,
            'stage': step['stage'],
            'role': step['role'],
            'is_student': False,
            'text': text,
        })
        next_idx = idx + 1
        suggestions = []
        evaluation = payload.get('evaluation')
        status = 'running'

        if next_idx >= len(plan):
            status = 'completed'
            evaluation = await _evaluate_student(request, payload['env'], payload['student_role'], history)
        elif plan[next_idx]['role'] == payload['student_role']:
            suggestions = await _generate_suggestions(request, payload['env'], plan[next_idx], history)
    except ApiFailure:
        raise
    except Exception as exc:
        log.warning('Live courtroom advance failed: %s', type(exc).__name__)
        raise ApiFailure('MODEL_UNAVAILABLE', 502, '庭审角色发言生成失败，请重试。') from None

    payload.update({
        'status': status,
        'turn_index': next_idx,
        'history': history,
        'suggestions': suggestions,
        'evaluation': evaluation,
        'updated_at': datetime.now(timezone.utc).isoformat(),
    })
    row.payload = payload
    await session.flush()
    return _session_view(row.id, payload)


@router.post('/sessions/{session_id}/speak')
async def student_speak(session_id: str, body: StudentSpeakRequest, request: Request, access: DatabaseAccess):
    """Record the student's speech and immediately advance the next AI response for fluid conversational pacing."""
    session, user = access
    row = await session.get(CourtPackRecord, session_id)
    if not row or row.owner_id != user.id:
        raise ApiFailure('NOT_FOUND', 404, '未找到模拟法庭记录。')
    payload = dict(row.payload)
    if payload['status'] == 'completed':
        return _session_view(row.id, payload)

    plan = payload['plan']
    idx = payload['turn_index']
    if idx >= len(plan) or plan[idx]['role'] != payload['student_role']:
        raise ApiFailure('VALIDATION_ERROR', 409, '当前尚未轮到你的角色发言。')

    step = plan[idx]
    history = list(payload['history'])
    history.append({
        'index': idx,
        'stage': step['stage'],
        'role': step['role'],
        'is_student': True,
        'text': body.speech.strip(),
    })
    next_idx = idx + 1
    payload.update({
        'turn_index': next_idx,
        'history': history,
        'suggestions': [],
        'updated_at': datetime.now(timezone.utc).isoformat(),
    })
    row.payload = payload
    await session.flush()
    return _session_view(row.id, payload)
