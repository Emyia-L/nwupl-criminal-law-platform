"""One owner-bound record per study question or submitted exercise."""
from uuid import uuid5, NAMESPACE_URL
from sqlalchemy import or_, select, text, tuple_
from contracts.models import VersionRef
from contracts.study import History, StudyActivity
from ..errors import ApiFailure
from ..storage.models import CourseEdition, LearningRecordRow
from ..storage.seed import digest


async def command(access, operation, key, body):
    session,user = access
    ident = uuid5(NAMESPACE_URL,f'criminal-law/study/{user.id}/{operation}/{key}')
    await session.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))'),{'key':str(ident)})
    row = await session.get(LearningRecordRow,ident)
    checksum = digest(body.model_dump(mode='json'))
    if row and (row.owner_id != user.id or row.payload.get('request_hash') != checksum):
        raise ApiFailure('IDEMPOTENCY_CONFLICT',409,'同一请求键已用于不同内容。')
    return ident,checksum,row


def save(access, ident, lesson, activity, payload):
    session,user = access
    session.add(LearningRecordRow(id=ident,owner_id=user.id,activity=activity,
        target_kind='crime',target_id=lesson.crime.id,target_version=lesson.crime.version,payload=payload))


async def history(access,cursor):
    session,user = access
    query = select(LearningRecordRow).where(LearningRecordRow.owner_id == user.id)
    if not user.teacher:
        query = query.where(LearningRecordRow.payload['teacher_preview'].as_boolean().is_not(True))
        course_version = LearningRecordRow.payload['edition'].as_integer()
        query = query.where(or_(course_version.is_(None),course_version.in_(select(CourseEdition.version)
                           .where(CourseEdition.reviewer_id.is_not(None)))))
    if cursor:
        previous = await session.get(LearningRecordRow,cursor)
        if not previous or previous.owner_id != user.id:
            raise ApiFailure('VALIDATION_ERROR',422,'学习记录游标无效。')
        query = query.where(tuple_(LearningRecordRow.created_at,LearningRecordRow.id) <
                            tuple_(previous.created_at,previous.id))
    rows = (await session.scalars(query.order_by(LearningRecordRow.created_at.desc(),LearningRecordRow.id.desc()).limit(31))).all()
    activities, recommended = [], []
    for row in rows[:30]:
        p = row.payload
        result = p.get('response',{})
        current = p.get('current',{})
        point = p.get('point_id')
        if point and result.get('result') == 'retry' and point not in recommended:
            recommended.append(point)
        activities.append(StudyActivity(id=row.id,activity=row.activity,target=VersionRef(id=row.target_id,version=row.target_version),
            analysis_id=row.analysis_id,trial_id=row.trial_id,report_version=p.get('report_version'),
            created_at=row.created_at,exercise=result.get('exercise'),feedback=result.get('feedback'),
            criteria=result.get('criteria',[]),edition=p.get('edition'),point_id=point,message=p.get('prompt') or row.activity,
            answer=result.get('answer') if row.activity=='exercise' else current.get('answer'),
            reference=result.get('reference'),result=result.get('result')))
    return History(activities=activities,recommended_knowledge_ids=recommended,next_cursor=rows[29].id if len(rows)>30 else None)
