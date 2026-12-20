"""Live external legal & real-time case collector with authoritative platform links and LLM feature tagging."""
from __future__ import annotations

import json
import logging
import re
from typing import Literal
from urllib.parse import quote
import xml.etree.ElementTree as ET

import httpx
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from .auth import DatabaseAccess
from .errors import ApiFailure

log = logging.getLogger(__name__)

router = APIRouter(prefix='/api/v1/external', tags=['external'])

PLATFORMS = {
    'flk': {
        'name': '国家法律法规数据库',
        'role': '官方权威法条与修正案',
        'home': 'https://flk.npc.gov.cn/',
    },
    'pkulaw': {
        'name': '北大法宝',
        'role': '案例法规优先',
        'home': 'https://www.pkulaw.com/',
    },
    'cnki': {
        'name': '中国知网',
        'role': '专题文献优先',
        'home': 'https://www.cnki.net/',
    },
    'wenshu': {
        'name': '中国裁判文书网',
        'role': '官方裁判文书',
        'home': 'https://wenshu.court.gov.cn/',
    },
}


def build_platform_url(platform: str, keyword: str, *, case_mode: bool = False) -> str:
    q = quote(keyword.strip() or '刑法', safe='')
    if platform == 'flk':
        return (
            'https://flk.npc.gov.cn/?searchType=title&sortTr=f_bbrq_s;desc'
            f'&gbrqStart=&gbrqEnd=&sxrqStart=&sxrqEnd=&sort=true&keyword={q}'
        )
    if platform == 'pkulaw':
        if case_mode:
            return f'https://www.pkulaw.com/case?keyword={q}'
        return f'https://www.pkulaw.com/law/adv?keyword={q}'
    if platform == 'cnki':
        return f'https://kns.cnki.net/kns8s/defaultresult/index?kw={q}'
    if platform == 'wenshu':
        return f'https://wenshu.court.gov.cn/website/wenshu/181217BMTKHNT2W0/index.html?s8=02&s21={q}'
    return f'https://cn.bing.com/search?q={q}'


async def _fetch_live_rss(query_text: str, timeout: float = 6.0, max_items: int = 8) -> list[dict]:
    """Fetch public live web news/legal snippets via Bing CN News RSS (sanctioned public RSS feed)."""
    url = f'https://cn.bing.com/news/search?q={quote(query_text, safe="")}&format=rss&mkt=zh-CN'
    headers = {'User-Agent': 'Mozilla/5.0 (compatible; NWUPL-CriminalLaw-Classroom/1.0)'}
    items: list[dict] = []
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(url, headers=headers)
            if resp.status_code != 200:
                return []
            root = ET.fromstring(resp.text)
            for node in root.findall('.//item')[:max_items]:
                title = (node.findtext('title') or '').strip()
                link = (node.findtext('link') or '').strip()
                desc = re.sub(r'<[^>]+>', '', (node.findtext('description') or '')).strip()
                pub = (node.findtext('pubDate') or '').strip()
                if title:
                    items.append(dict(title=title, link=link, snippet=desc[:360], published=pub))
    except Exception as exc:
        log.info('Live RSS fetch skipped or unavailable: %s', type(exc).__name__)
    return items


async def _call_llm_json(request: Request, system_prompt: str, user_prompt: str) -> list[dict]:
    settings = request.app.state.settings
    api_key = settings.assistant_api_key or settings.llm_api_key
    base_url = (settings.assistant_api_base_url or settings.llm_base_url or '').strip().rstrip('/')
    model = settings.assistant_model or settings.llm_model
    if not api_key or not base_url or not model:
        raise ApiFailure('MODEL_NOT_CONFIGURED', 503, '模型尚未配置，暂无法执行 AI 自动抓取与标注。')

    if base_url.endswith('/chat/completions'):
        endpoint = base_url
    elif base_url.endswith('/v1'):
        endpoint = f'{base_url}/chat/completions'
    else:
        endpoint = f'{base_url}/v1/chat/completions'

    async with httpx.AsyncClient(timeout=max(settings.llm_timeout_seconds, 45), trust_env=settings.llm_trust_env) as client:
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
                'temperature': 0.2,
            },
        )
        resp.raise_for_status()
        content = resp.json()['choices'][0]['message']['content'].strip()

    # Extract JSON array from markdown fenced block or plain JSON
    m = re.search(r'```(?:json)?\s*(\[[\s\S]*?\])\s*```', content)
    raw_json = m.group(1) if m else content
    if not raw_json.startswith('['):
        st = raw_json.find('[')
        en = raw_json.rfind(']')
        if st != -1 and en > st:
            raw_json = raw_json[st:en + 1]
    parsed = json.loads(raw_json)
    if not isinstance(parsed, list):
        raise ValueError('Expected JSON list')
    return parsed


class LegalFetchRequest(BaseModel):
    keyword: str = Field(default='', max_length=200)
    focus: Literal['all', 'statute', 'paper', 'norm'] = 'all'
    platforms: list[Literal['flk', 'pkulaw', 'cnki', 'wenshu', 'web']] = Field(
        default_factory=lambda: ['flk', 'pkulaw', 'cnki', 'wenshu']
    )
    limit: int = Field(default=6, ge=1, le=10)


class CaseFetchRequest(BaseModel):
    keyword: str = Field(default='', max_length=200)
    mode: Literal['auto', 'targeted'] = 'auto'
    limit: int = Field(default=5, ge=1, le=8)


@router.get('/platforms')
async def list_platforms(_access: DatabaseAccess):
    return {'platforms': PLATFORMS}


@router.post('/legal-fetch')
async def legal_fetch(body: LegalFetchRequest, request: Request, _access: DatabaseAccess):
    kw = body.keyword.strip() or '刑法修正案 司法解释'
    focus_map = {
        'all': '最新法律修正文本、核心司法解释、配套规范文件以及代表性专题学术论文',
        'statute': '最新刑法修正案文本、有效法律条文与核心司法解释',
        'paper': '中国知网（CNKI）刑法学核心期刊专题学术论文与理论争点文献',
        'norm': '最高法/最高检/公安部等部门配套规范性文件、会议纪要与立案追诉标准',
    }
    rss_query = f'{kw} 刑法 法规 司法解释' if body.focus != 'paper' else f'{kw} 刑法 论文 法学研究'
    live_snippets = await _fetch_live_rss(rss_query, max_items=6)

    sys_prompt = (
        '你是中国刑法学权威法律检索与文献编撰助手，对接「国家法律法规数据库」「北大法宝」「中国知网」「中国裁判文书网」四大平台。'
        '请根据用户的检索主题、偏重类型以及实时网络资讯，整理出真实、准确、具有教学参考价值的权威条目，并为每条打上2-4个精炼特征标签。\n'
        '严格只输出一个 JSON 数组（不要任何额外说明），每个元素包含字段：\n'
        '- title: 完整规范的文件名、法规全称或论文题目（含发布机关或年份）\n'
        '- primary_platform: "flk" | "pkulaw" | "cnki" | "wenshu"\n'
        '- platform_label: 展示来源名，如 "国家法律法规数据库／北大法宝" 或 "中国知网（文献优先）"\n'
        '- search_keyword: 适合在上述平台精确命中的检索词（简明精准，空格分隔）\n'
        '- tags: 字符串数组，2-4个短标签（如 ["最新修正", "司法解释", "量刑标准"] 或 ["专题论文", "罪名界分"]）\n'
        '- summary: 2-3句专业教学解读，清晰点明效力层级（如区分司法解释与规范性文件）、核心规则或与教材对照阅读的提示\n'
        '- published_hint: 年份或施行状态（如 "2024年3月1日施行" 或 "2025年核心期刊"）\n'
        '- source_url: 如果该条目直接来自下方实时网络资讯则填入其 link，否则留空字符串 ""'
    )
    user_prompt = json.dumps(
        {
            'keyword': kw,
            'focus': focus_map[body.focus],
            'selected_platforms': [PLATFORMS[p]['name'] for p in body.platforms if p in PLATFORMS],
            'count': body.limit,
            'live_web_snippets': live_snippets,
        },
        ensure_ascii=False,
    )

    try:
        raw_items = await _call_llm_json(request, sys_prompt, user_prompt)
    except ApiFailure:
        raise
    except Exception as exc:
        log.warning('External legal fetch failed: %s', type(exc).__name__)
        raise ApiFailure('EXTERNAL_FETCH_FAILED', 502, '权威平台抓取与标注暂时失败，请稍后重试。') from None

    results = []
    for item in raw_items[: body.limit]:
        if not isinstance(item, dict) or not item.get('title'):
            continue
        p_code = item.get('primary_platform') if item.get('primary_platform') in PLATFORMS else 'flk'
        s_kw = str(item.get('search_keyword') or kw).strip()
        src_url = str(item.get('source_url') or '').strip()
        direct_url = src_url if src_url.startswith(('http://', 'https://')) else build_platform_url(p_code, s_kw)

        # Build secondary quick links across the 4 authoritative platforms
        quick_links = [
            dict(platform='flk', label='国家法律法规数据库', url=build_platform_url('flk', s_kw)),
            dict(platform='pkulaw', label='北大法宝', url=build_platform_url('pkulaw', s_kw)),
            dict(platform='cnki', label='中国知网', url=build_platform_url('cnki', s_kw)),
            dict(platform='wenshu', label='中国裁判文书网', url=build_platform_url('wenshu', s_kw)),
        ]
        results.append(dict(
            title=str(item['title']).strip(),
            primary_platform=p_code,
            platform_label=str(item.get('platform_label') or PLATFORMS[p_code]['name']),
            search_keyword=s_kw,
            direct_url=direct_url,
            tags=[str(t).strip() for t in (item.get('tags') or [])[:4] if str(t).strip()],
            summary=str(item.get('summary') or '').strip(),
            published_hint=str(item.get('published_hint') or '').strip(),
            platform_links=quick_links,
        ))

    return dict(
        keyword=kw,
        focus=body.focus,
        live_web_hits=len(live_snippets),
        items=results,
    )


@router.post('/case-fetch')
async def case_fetch(body: CaseFetchRequest, request: Request, _access: DatabaseAccess):
    kw = body.keyword.strip()
    if kw:
        rss_query = f'{kw} 法院 判刑 判决 案例'
        topic_desc = f'定向围绕「{kw}」抓取最新实务刑事案例与审判过程'
    else:
        rss_query = '最高法 刑事 典型案例 判决 盗窃 诈骗 受贿 职务侵占'
        topic_desc = '自动搜集近期新发及最高法/最高检发布的典型刑事案例（涵盖财产罪、人身罪、贪污贿赂、网络犯罪等）'

    live_snippets = await _fetch_live_rss(rss_query, max_items=8)

    sys_prompt = (
        '你是中国刑法实务案例搜集与教学标注助手，对接「中国裁判文书网」「北大法宝（案例优先）」及实时法院/检察院公开发布渠道。'
        '请结合下方实时抓取的网络案例资讯（优先采用真实新发案例，并补充对应罪名的代表性实务案例），整理出结构清晰的案件信息与审判过程。\n'
        '严格只输出一个 JSON 数组（不要任何额外说明），每个元素包含字段：\n'
        '- title: 案件标题（如 "张某等利用技术手段窃取虚拟财产盗窃案"）\n'
        '- crime_tags: 涉及的具体罪名数组（如 ["盗窃罪"]）\n'
        '- feature_tags: 2-3个实务特征标签（如 ["实时新发", "数额认定", "罪名界分"]）\n'
        '- platform_label: 来源标注（如 "中国裁判文书网／北大法宝" 或具体公开报道来源）\n'
        '- search_keyword: 在裁判文书网/北大法宝可命中的精准检索词\n'
        '- published_date: 发布年份或近期时间标注\n'
        '- facts: 2-4句完整案情简介（时间、地点、涉案行为、涉案金额或危害后果）\n'
        '- trial_process: 2-3句审判过程与裁判要点（公诉指控、控辩焦点、法院裁判理由与量刑结果）\n'
        '- source_url: 若直接源自下方实时网络资讯则填其 link，否则留空字符串 ""'
    )
    user_prompt = json.dumps(
        {
            'mode': body.mode,
            'keyword': kw or '全平台重点罪名最新案例',
            'task': topic_desc,
            'count': body.limit,
            'live_web_snippets': live_snippets,
        },
        ensure_ascii=False,
    )

    try:
        raw_items = await _call_llm_json(request, sys_prompt, user_prompt)
    except ApiFailure:
        raise
    except Exception as exc:
        log.warning('External case fetch failed: %s', type(exc).__name__)
        raise ApiFailure('EXTERNAL_FETCH_FAILED', 502, '实时案例抓取与标注暂时失败，请稍后重试。') from None

    results = []
    for item in raw_items[: body.limit]:
        if not isinstance(item, dict) or not item.get('title'):
            continue
        s_kw = str(item.get('search_keyword') or kw or item['title']).strip()
        src_url = str(item.get('source_url') or '').strip()
        direct_url = src_url if src_url.startswith(('http://', 'https://')) else build_platform_url('wenshu', s_kw, case_mode=True)
        facts = str(item.get('facts') or '').strip()
        trial = str(item.get('trial_process') or '').strip()
        results.append(dict(
            title=str(item['title']).strip(),
            crime_tags=[str(t).strip() for t in (item.get('crime_tags') or [])[:4] if str(t).strip()],
            feature_tags=[str(t).strip() for t in (item.get('feature_tags') or [])[:4] if str(t).strip()],
            platform_label=str(item.get('platform_label') or '中国裁判文书网／北大法宝'),
            search_keyword=s_kw,
            published_date=str(item.get('published_date') or '').strip(),
            facts=facts,
            trial_process=trial,
            direct_url=direct_url,
            platform_links=[
                dict(platform='wenshu', label='中国裁判文书网', url=build_platform_url('wenshu', s_kw, case_mode=True)),
                dict(platform='pkulaw', label='北大法宝案例', url=build_platform_url('pkulaw', s_kw, case_mode=True)),
                dict(platform='flk', label='国家法律法规数据库', url=build_platform_url('flk', (item.get('crime_tags') or [s_kw])[0])),
            ],
            analysis_ready_text=f"【案件名称】{item['title']}\n【案情经过】{facts}\n【审判过程与争点】{trial}",
        ))

    return dict(
        keyword=kw,
        mode=body.mode,
        live_web_hits=len(live_snippets),
        items=results,
    )
