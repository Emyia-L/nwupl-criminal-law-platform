import json

from sqlalchemy import select
from contracts.models import Citation, Contract
from contracts.study import DialogueTurn, Progress
from ..errors import ApiFailure
from ..research.ranking import tokens
from ..runtime.config import RuntimeFailure
from ..runtime.records import RunContext
from ..storage.models import LearningRecordRow
from ..storage.seed import digest
from .activities import command, save
from .editions import edition, lesson_for


class TopicChoice(Contract):
    point_id: str


CONCEPTS = (
    ('控制','支配','占有'), ('交付','交给','递出'), ('数额','金额','价款'),
    ('地域','地区','省份'), ('认识','相信','误信'), ('观点','学说','主张'),
)


async def select_topic(lesson, question, runtime, user):
    for key,guide in lesson.guides.items():
        if guide.question == question:
            return key,'preset'
    matches = {key:sum(len(term) for term in guide.aliases if term in question) for key,guide in lesson.guides.items()}
    ranked = sorted(matches, key=matches.get, reverse=True)
    if matches[ranked[0]] and (len(ranked)==1 or matches[ranked[0]] > matches[ranked[1]]):
        return ranked[0],'keyword'
    if runtime:
        # Expose only public question titles. The model selects a topic, never a hint or an answer.
        try:
            result = await runtime.langgraph_structured(TopicChoice,[
                ('system','仅把问题映射到相关的课程主题编号。不相关或不确定时返回 unknown。'),
                ('human',json.dumps({'topics':{k:g.question for k,g in lesson.guides.items()},'question':question},ensure_ascii=False))],
                RunContext(owner_id=user.id,input_versions=(lesson.crime,)))
            if result.point_id in lesson.guides:
                return result.point_id,'model'
        except RuntimeFailure:
            pass
    # Compare only with student-facing knowledge point text. Generic question words
    # cannot on their own select a legal topic when the provider is offline.
    words = set(tokens(question)) - {'什么','如何','怎么','是否','哪些','怎样','可以','一个','应当','需要'}
    overlap = {}
    for point in lesson.points:
        visible = ' '.join([point.title,point.course_note,*point.levels.model_dump().values()])
        shared_concepts = sum(any(t in question for t in group) and any(t in visible for t in group)
                              for group in CONCEPTS)
        overlap[point.id] = len(words.intersection(tokens(visible))) + 2*shared_concepts
    order = sorted(overlap,key=overlap.get,reverse=True)
    if overlap[order[0]] >= 3 and (len(order)==1 or overlap[order[0]] >= overlap[order[1]]+2):
        return order[0],'local_retrieval'
    raise ApiFailure('UNKNOWN_REFERENCE',422,'请选择本卡列出的课程问题，或补充你想核对的事实。')


def citations(row,point):
    return [Citation(span_id=k,quoted_text=row.payload['sources'][k]['span']['text'],
                     claim='本知识点的出处',existence='verified') for k in point.source_ids]


async def start(access, body, key, runtime):
    course = await edition(access,body.edition)
    lesson = lesson_for(course,body.crime_id)
    ident,checksum,existing = await command(access,'question',key,body)
    if existing:
        return Progress.model_validate(existing.payload['response'])
    if body.reveal_answer and body.mode == 'guided':
        raise ApiFailure('VALIDATION_ERROR',422,'请先进入教学问答，再主动揭示解释。')
    point_id,routing = await select_topic(lesson,body.question,runtime,access[1])
    point = next(p for p in lesson.points if p.id == point_id)
    guide = lesson.guides[point_id]
    direct = body.mode == 'direct'
    answer = guide.explanation + ' ' + getattr(point.levels,body.depth) if direct else guide.hints[0]
    view = Progress(session_id=ident,edition=course.version,crime_id=lesson.crime.id,point_id=point_id,mode=body.mode,question=body.question,
        step=1,total=len(guide.hints),revealed=direct,answer=answer,citations=citations(course,point),
        dialogue=[DialogueTurn(answer=answer)],routing=routing)
    data = view.model_dump(mode='json')
    save(access,ident,lesson,'study',dict(request_hash=checksum,edition=course.version,point_id=point_id,
         depth=body.depth,prompt=body.question,response=data,current=data,receipts={}))
    return view


async def owned(access,ident,lock=False):
    session,user = access
    query = select(LearningRecordRow).where(LearningRecordRow.id==ident,LearningRecordRow.owner_id==user.id,
                                           LearningRecordRow.activity=='study')
    record = await session.scalar(query.with_for_update() if lock else query)
    if not record or 'current' not in record.payload:
        raise ApiFailure('NOT_FOUND',404,'未找到本人的问答。')
    course = await edition(access,record.payload['edition'])
    return record,course


async def advance(access,ident,body,key):
    record,course = await owned(access,ident,True)
    data = record.payload
    checksum = digest(body.model_dump(mode='json'))
    replay = data['receipts'].get(key)
    if replay:
        if replay['hash'] != checksum:
            raise ApiFailure('IDEMPOTENCY_CONFLICT',409,'同一请求键已用于不同回答。')
        return Progress.model_validate(replay['view'])
    view = Progress.model_validate(data['current'])
    if view.revealed or body.expected_step != view.step:
        raise ApiFailure('VERSION_CONFLICT',409,'问答状态已变化，请重新打开当前进度。')
    lesson = lesson_for(course,record.target_id)
    guide = lesson.guides[view.point_id]
    if body.action == 'reveal':
        point = next(p for p in lesson.points if p.id == view.point_id)
        view.answer = guide.explanation + ' ' + getattr(point.levels,data['depth'])
        view.revealed = True
    else:
        if view.step >= view.total:
            raise ApiFailure('INVALID_STATE',409,'提示已用完，可主动揭示解释。')
        feedback = ''
        if body.reply:
            terms = [word for word in guide.aliases if word in body.reply]
            feedback = f'你提到了“{terms[0]}”。请说明哪些材料能支持这一点。' if terms else '请把你的看法对应到一个具体事实。'
        view.answer = feedback + guide.hints[view.step]
        view.step += 1
    view.dialogue = [*view.dialogue,DialogueTurn(reply=body.reply,answer=view.answer)]
    result = view.model_dump(mode='json')
    record.payload = {**data,'current':result,
                      'receipts':{**data['receipts'],key:dict(hash=checksum,view=result)}}
    return view
