"""Authenticated structured reading curriculum & case library built from verified source-owned excerpts."""
from __future__ import annotations

import json
from functools import lru_cache
from fastapi import APIRouter
from ..auth import DatabaseAccess
from ..errors import ApiFailure
from ..settings import ROOT
from ..storage.models import ContentVersion
from ..access.service import AccessService
from contracts.models import LegalSource
from .text_clean import (
    build_case_bubbles,
    build_lecture_bubbles,
    build_slides_bubbles,
    build_statute_bubbles,
    build_textbook_bubbles,
)

router = APIRouter(prefix='/api/v1/material-course', tags=['study'])


@lru_cache(maxsize=1)
def course() -> dict:
    return json.loads((ROOT / 'content/courses/material-reading.json').read_text('utf8'))


async def _resolve_blocks(access: DatabaseAccess, blocks: list[dict]) -> tuple[str, list[dict]]:
    if not blocks:
        return '', []
    session, user = access
    spans = {}
    titles: dict[str, str] = {}
    for ref in {b['source']['id']: b['source'] for b in blocks}.values():
        row = await session.get(ContentVersion, ('source', ref['id'], ref['version']))
        if not row or row.access_scope != 'public' or (row.status != 'published' and not user.teacher):
            raise ApiFailure('NOT_FOUND', 404, '课程原文尚未发布。')
        source = AccessService._consistent(row, LegalSource)
        titles[ref['id']] = source.title
        spans.update({s.id: s for s in source.spans})
    source_title = ' / '.join(dict.fromkeys(titles.values()))
    resolved = [dict(heading=b['heading'], title=b['title'], span=spans[b['span_id']]) for b in blocks]
    return source_title, resolved


def _find_chapter(chapter_id: str) -> dict:
    chapter = next((c for c in course()['chapters'] if c['id'] == chapter_id), None)
    if not chapter:
        raise ApiFailure('NOT_FOUND', 404, '未找到课程章节。')
    return chapter


@router.get('')
async def index(access: DatabaseAccess):
    data = course()
    chapters = []
    for ch in data['chapters']:
        chapters.append(dict(
            id=ch['id'],
            number=ch['number'],
            title=ch['title'],
            crime_count=ch['crime_count'],
            ppt_section_count=ch['ppt_section_count'],
            case_count=len(ch.get('cases', [])),
            crime_groups=[
                dict(
                    id=g['id'],
                    title=g['title'],
                    crimes=[
                        dict(
                            id=c['id'],
                            name=c['name'],
                            full_title=c['full_title'],
                            article_label=c['article_label'],
                            has_lecture=c['has_lecture'],
                            has_slides=c['has_slides'],
                            has_textbook=c['has_textbook'],
                            has_statutes=c['has_statutes'],
                            case_count=len(c.get('related_cases', [])),
                        )
                        for c in g['crimes']
                    ],
                )
                for g in ch['crime_groups']
            ],
            sections=[
                dict(
                    id=s['id'],
                    title=s['title'],
                    kind=s['kind'],
                    items=[dict(id=it['id'], title=it['title']) for it in s['items']],
                )
                for s in ch['sections']
            ],
        ))
    return dict(
        title=data['title'],
        version=data['version'],
        summary=data['summary'],
        chapters=chapters,
    )


@router.get('/cases')
async def cases_index(access: DatabaseAccess):
    """Structured case library index: 大罪（章节）-> 个罪 -> 对应案例列表."""
    data = course()
    chapters = []
    total_cases = 0
    for ch in data['chapters']:
        ch_cases = ch.get('cases', [])
        total_cases += len(ch_cases)
        # Collect crimes that have at least one linked case, plus all crimes for easy cross-navigation
        crimes_with_cases = []
        for g in ch['crime_groups']:
            for c in g['crimes']:
                if c.get('related_cases'):
                    crimes_with_cases.append(dict(
                        id=c['id'],
                        name=c['name'],
                        article_label=c['article_label'],
                        case_ids=[rc['id'] for rc in c['related_cases']],
                    ))
        chapters.append(dict(
            id=ch['id'],
            number=ch['number'],
            title=ch['title'],
            case_count=len(ch_cases),
            crimes=crimes_with_cases,
            cases=[
                dict(
                    id=cs['id'],
                    title=cs['title'],
                    chapter_id=cs['chapter_id'],
                    chapter_number=cs['chapter_number'],
                    chapter_title=cs['chapter_title'],
                    linked_crimes=cs['linked_crimes'],
                )
                for cs in ch_cases
            ],
        ))
    return dict(total_cases=total_cases, chapters=chapters)


@router.get('/cases/{case_id}')
async def case_detail(case_id: str, access: DatabaseAccess):
    data = course()
    for ch in data['chapters']:
        cs = next((x for x in ch.get('cases', []) if x['id'] == case_id), None)
        if cs:
            st, en = cs['range']
            _src_title, resolved = await _resolve_blocks(access, ch['blocks'][st:en])
            bubbles = build_case_bubbles(resolved, cs['title'])
            return dict(
                id=cs['id'],
                title=cs['title'],
                chapter_id=cs['chapter_id'],
                chapter_number=cs['chapter_number'],
                chapter_title=cs['chapter_title'],
                linked_crimes=cs['linked_crimes'],
                bubbles=bubbles,
            )
    raise ApiFailure('NOT_FOUND', 404, '未找到该案例资料。')


@router.get('/{chapter_id}/crimes/{crime_id}')
async def crime_lesson(chapter_id: str, crime_id: str, access: DatabaseAccess):
    chapter = _find_chapter(chapter_id)
    found_crime = None
    group_title = ''
    for g in chapter['crime_groups']:
        for c in g['crimes']:
            if c['id'] == crime_id:
                found_crime = c
                group_title = g['title']
                break
        if found_crime:
            break
    if not found_crime:
        raise ApiFailure('NOT_FOUND', 404, '未找到该罪名专题。')

    all_blocks = chapter['blocks']
    lecture = None
    lecture_opening = ''
    if found_crime['lecture']:
        st, en = found_crime['lecture']
        _src_title, resolved = await _resolve_blocks(access, all_blocks[st:en])
        bubbles = build_lecture_bubbles(resolved, found_crime['name'])
        lecture = dict(bubbles=bubbles)
        if bubbles and bubbles[0]['paragraphs']:
            lecture_opening = '\n'.join(bubbles[0]['paragraphs'][:2])

    slides = None
    if found_crime['slides']:
        st, en = found_crime['slides']
        _src_title, resolved = await _resolve_blocks(access, all_blocks[st:en])
        bubbles = build_slides_bubbles(resolved)
        if bubbles:
            slides = dict(bubbles=bubbles)

    textbook = None
    if found_crime['textbook']:
        st, en = found_crime['textbook']
        _src_title, resolved = await _resolve_blocks(access, all_blocks[st:en])
        bubbles = build_textbook_bubbles(resolved, found_crime['name'])
        if bubbles:
            textbook = dict(bubbles=bubbles)

    statutes = []
    overview_parts: list[str] = []
    for stat in found_crime['statutes']:
        st, en = stat['range']
        _src_title, resolved = await _resolve_blocks(access, all_blocks[st:en])
        pure_statute, bubbles = build_statute_bubbles(resolved, stat['article'], stat['title'])
        if pure_statute:
            overview_parts.append(pure_statute)
        if bubbles:
            statutes.append(dict(
                article=stat['article'],
                title=stat['title'],
                bubbles=bubbles,
            ))

    # Un-fragmented original statutory/normative passage shown first upon clicking a crime
    overview_text = '\n\n'.join(overview_parts) if overview_parts else lecture_opening

    return dict(
        crime=dict(
            id=found_crime['id'],
            name=found_crime['name'],
            full_title=found_crime['full_title'],
            article_label=found_crime['article_label'],
            chapter_id=chapter['id'],
            chapter_number=chapter['number'],
            chapter_title=chapter['title'],
            group_title=group_title,
            related_cases=found_crime.get('related_cases', []),
        ),
        overview_text=overview_text,
        lecture=lecture,
        slides=slides,
        textbook=textbook,
        statutes=statutes,
    )


@router.get('/{chapter_id}/sections/{section_id}')
async def section_lesson(chapter_id: str, section_id: str, access: DatabaseAccess, item_id: str | None = None):
    chapter = _find_chapter(chapter_id)
    section = next((s for s in chapter['sections'] if s['id'] == section_id), None)
    if not section:
        for s in chapter['sections']:
            it = next((i for i in s['items'] if i['id'] == section_id), None)
            if it:
                st, en = it['range']
                _src_title, resolved = await _resolve_blocks(access, chapter['blocks'][st:en])
                return dict(
                    title=it['title'],
                    section_title=s['title'],
                    chapter_number=chapter['number'],
                    chapter_title=chapter['title'],
                    bubbles=build_lecture_bubbles(resolved, it['title']),
                )
        raise ApiFailure('NOT_FOUND', 404, '未找到章节专题。')

    target = section
    if item_id:
        it = next((i for i in section['items'] if i['id'] == item_id), None)
        if not it:
            raise ApiFailure('NOT_FOUND', 404, '未找到专题子项。')
        target = it

    st, en = target['range']
    _src_title, resolved = await _resolve_blocks(access, chapter['blocks'][st:en])
    return dict(
        title=target['title'],
        section_title=section['title'],
        chapter_number=chapter['number'],
        chapter_title=chapter['title'],
        bubbles=build_lecture_bubbles(resolved, target['title']),
    )


@router.get('/{chapter_id}')
async def chapter_full(chapter_id: str, access: DatabaseAccess):
    chapter = _find_chapter(chapter_id)
    word_ref_id = chapter['source']['id']
    word_blocks = [b for b in chapter['blocks'] if b['source']['id'] == word_ref_id]
    _src_title, resolved = await _resolve_blocks(access, word_blocks)
    return dict(
        title=f"第{chapter['number']}章 {chapter['title']}（全章精讲）",
        chapter_number=chapter['number'],
        chapter_title=chapter['title'],
        bubbles=build_lecture_bubbles(resolved, chapter['title']),
    )
