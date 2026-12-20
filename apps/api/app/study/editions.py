"""Build stand-alone, reviewable course snapshots from versioned public-scope excerpts."""
from sqlalchemy import select, text
from contracts.models import Citation, Crime, KnowledgePoint, LegalSource, Review, VersionRef
from contracts.research import CitationCheck
from contracts.study import Card, CourseCatalog, CoursePack, Evidence, Problem
from ..access.service import AccessService
from ..errors import ApiFailure
from ..research.catalog import indexed_source
from ..research.citations import check_citation
from ..settings import ROOT
from ..storage.models import ContentVersion, CourseEdition, SourceSpanRecord
from ..storage.seed import digest, SeedConflict

OUTLINE = {
    '侵犯财产罪': ('盗窃罪 诈骗罪 抢劫罪 抢夺罪 侵占罪 职务侵占罪 敲诈勒索罪 故意毁坏财物罪', 1),
    '人身相关': ('故意杀人罪 故意伤害罪 过失致人死亡罪 过失致人重伤罪 非法拘禁罪 绑架罪', 9),
    '公共安全相关': ('交通肇事罪 危险驾驶罪 放火罪 以危险方法危害公共安全罪', 15),
    '社会管理相关': ('妨害公务罪 袭警罪 帮助信息网络犯罪活动罪 掩饰、隐瞒犯罪所得、犯罪所得收益罪 伪证罪 窝藏、包庇罪', 19),
}


def import_course(session, path=ROOT/'content/courses/property-v1.json', *, pack=None):
    if pack is None:
        pack = CoursePack.model_validate_json(path.read_bytes())
    session.execute(text('SELECT pg_advisory_xact_lock(336471133260)'))
    crimes, sources = {}, {}
    for lesson in pack.lessons:
        case = session.get(ContentVersion, ('case',lesson.case_id,lesson.case_version))
        if not case or case.access_scope != 'public':
            raise SeedConflict('COURSE_CASE_MISSING')
        row = session.get(ContentVersion, ('crime', lesson.crime.id, lesson.crime.version))
        if not row or row.access_scope != 'public':
            raise SeedConflict('COURSE_CRIME_MISSING')
        crime = AccessService._consistent(row, Crime)
        crimes[crime.ref.id] = dict(name=crime.name, chapter=crime.chapter)
    ids = {s for lesson in pack.lessons for point in lesson.points for s in point.source_ids}
    ids.update(s for pair in pack.comparisons for dimension in pair.dimensions for s in dimension.source_ids)
    for key in sorted(ids):
        record = session.get(SourceSpanRecord, key)
        if not record:
            raise SeedConflict('COURSE_SPAN_MISSING')
        row = session.get(ContentVersion, ('source', record.source_id, record.source_version))
        if not row or row.access_scope != 'public':
            raise SeedConflict('COURSE_SOURCE_MISSING')
        source = AccessService._consistent(row, LegalSource)
        checked = check_citation([indexed_source(source)], CitationCheck(source=source.ref,span_id=key,
                                 quoted_text=record.text,claim=record.text))
        span = next((s for s in checked.context if s.id == key), None)
        if checked.existence != 'verified' or not span or span.text != record.text or span.locator != record.locator:
            raise SeedConflict('COURSE_SPAN_MISMATCH')
        sources[key] = Evidence(span=span,title=source.title,url=str(source.url) if source.url else None,kind=source.kind,
            applicability=source.consolidation_note).model_dump(mode='json')
    snapshot = dict(pack=pack.model_dump(mode='json'), crimes=crimes, sources=sources)
    checksum = digest(snapshot)
    row = session.get(CourseEdition, pack.version)
    if row:
        if row.checksum != checksum or digest(row.payload) != checksum:
            raise SeedConflict('COURSE_VERSION_CONFLICT')
        return 'unchanged'
    session.add(CourseEdition(version=pack.version, checksum=checksum, payload=snapshot))
    return 'inserted'


async def edition(access, version=None, *, required=True, lock=False):
    session,user = access
    query = select(CourseEdition).order_by(CourseEdition.version.desc()).limit(1)
    if version is not None:
        query = query.where(CourseEdition.version == version)
    if not user.teacher:
        query = query.where(CourseEdition.reviewer_id.is_not(None))
    if lock:
        query = query.with_for_update()
    row = await session.scalar(query)
    if required and row is None:
        raise ApiFailure('NOT_FOUND',404,'未找到已授权的课程版本。')
    return row


def review(row):
    return Review(status='published' if row.reviewer_id else 'pending_review',
                  reviewer_id=row.reviewer_id, reviewed_at=row.reviewed_at)


def content(row):
    return CoursePack.model_validate(row.payload['pack'])


def lesson_for(row, crime_id):
    for lesson in content(row).lessons:
        if lesson.crime.id == crime_id:
            return lesson
    raise ApiFailure('NOT_FOUND',404,'本版本未建设该知识卡。')


def summary(row, lesson):
    pairs = content(row).comparisons
    related = sorted({c for pair in pairs if lesson.crime.id in pair.crimes for c in pair.crimes if c != lesson.crime.id})
    source_ids = dict.fromkeys(s for point in lesson.points for s in point.source_ids)
    refs = [row.payload['sources'][s]['span']['source'] for s in source_ids]
    return Crime(ref=lesson.crime, **row.payload['crimes'][lesson.crime.id], review=review(row),
        knowledge_ids=[p.id for p in lesson.points], related_crime_ids=related,
        source_refs=[r for i,r in enumerate(refs) if r not in refs[:i]])


def catalog(row):
    outline = {chapter:{f'CR{i:02}':name for i,name in enumerate(names.split(),start)}
               for chapter,(names,start) in OUTLINE.items()}
    lessons = content(row).lessons if row else []
    points = []
    for lesson in lessons:
        for point in lesson.points:
            items = [Evidence.model_validate(row.payload['sources'][s]) for s in point.source_ids]
            points.append(KnowledgePoint(ref=VersionRef(id=point.id,version=row.version), title=point.title,
                crime_ids=[lesson.crime.id], normative_explanation=' '.join(e.span.text for e in items if e.kind=='statute'),
                course_viewpoint=point.course_note, review=review(row), citations=[
                    Citation(span_id=e.span.id,quoted_text=e.span.text,claim='课程引用原文',existence='verified') for e in items]))
    return CourseCatalog(edition=row.version if row else None, review=review(row) if row else None,
        outline=outline, crimes=[summary(row,l) for l in lessons], knowledge_points=points)


def card(row, crime_id):
    lesson = lesson_for(row, crime_id)
    ids = dict.fromkeys(s for p in lesson.points for s in p.source_ids)
    return Card(**summary(row,lesson).model_dump(), edition=row.version, case_version=lesson.case_version,
        **lesson.model_dump(include={'case_id','overview','elements','penalty','general','pitfall','points'}),
        questions={k:g.question for k,g in lesson.guides.items()},
        exercises=[Problem(**e.model_dump(include=set(Problem.model_fields))) for e in lesson.exercises],
        evidence=[row.payload['sources'][s] for s in ids])
