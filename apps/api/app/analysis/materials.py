from sqlalchemy import select
from contracts.analysis import Basis, CaseOption, Passage
from contracts.api import SearchRequest
from contracts.models import LegalSource, TeachingCase
from ..access.service import AccessService
from ..errors import ApiFailure
from ..research.catalog import indexed_source, visible_rows
from ..research.search import search
from ..research.uploads import own_upload
from ..storage.models import ContentVersion, ResearchUpload


async def options(session,user):
    rows = await session.scalars(visible_rows(user).where(ContentVersion.kind=='case'))
    return [CaseOption(ref=r.payload['ref'],title=r.payload['title'],status=r.status) for r in rows]


async def prepare(session,user,body):
    passages, initial, hints = [], [], []
    title = '自定义案例'
    preview = False
    selected = set(body.material_ids)
    found = set()
    if body.case:
        row = await session.scalar(visible_rows(user).where(ContentVersion.kind=='case',
            ContentVersion.id==body.case.id, ContentVersion.version==body.case.version))
        if not row:
            raise ApiFailure('NOT_FOUND',404,'该案例版本不可访问。')
        case = AccessService._consistent(row,TeachingCase)
        preview = row.status!='published'
        title,hints = case.title,case.crime_ids
        if not selected:
            passages.append(Passage(id='background',title=title,locator='案情背景',text=case.background))
        for m in case.materials:
            if not selected or m.id in selected:
                passages.append(Passage(id=m.id,title=title,locator=m.title,text=m.text))
                found.add(m.id)
        initial = [f.model_dump(mode='json') for f in case.facts if f.material_ids and set(f.material_ids)<=found]
    if body.text:
        passages.append(Passage(id='input.text',title='输入文字',locator='原始输入',text=body.text))
    uploads = {}
    for uid in body.upload_ids:
        uploads[uid] = await own_upload(session,user,uid)
    remaining = selected-found
    if remaining:
        # Only search the caller's uploads. A guessed span ID cannot import another user's material.
        own = await session.scalars(select(ResearchUpload).where(ResearchUpload.owner_id==user.id,ResearchUpload.status=='parsed'))
        for r in own:
            if any(s['id'] in remaining for s in r.spans):
                uploads[r.id]=r
    for uid,row in uploads.items():
        if row.status!='parsed':
            raise ApiFailure('INVALID_STATE',422,'所选文件尚无可解析正文，请选择带文本层的材料。')
        for s in row.spans:
            if uid in body.upload_ids or s['id'] in selected:
                passages.append(Passage(id=s['id'],title=row.filename,locator=s['locator'],text=s['text']))
                found.add(s['id'])
    if selected-found:
        raise ApiFailure('UNKNOWN_REFERENCE',422,'选定的材料不存在或不可访问。')
    if not passages or len(passages)>240 or sum(len(p.text) for p in passages)>48000:
        raise ApiFailure('VALIDATION_ERROR',422,'请提供正文；单次支持 240 个片段、共 48000 字，可选择部分片段。')
    if len({p.id for p in passages})!=len(passages):
        raise ApiFailure('VALIDATION_ERROR',422,'输入材料编号发生冲突。')
    # Visible rows are ordered by descending version within each source.
    latest = {}
    for row in await session.scalars(visible_rows(user).where(ContentVersion.kind=='source')):
        latest.setdefault(row.id,row)
    docs = [indexed_source(AccessService._consistent(r,LegalSource)) for r in latest.values()]
    query = ' '.join(p.text for p in passages)[:400]
    hits = search(docs,SearchRequest(query=query,mode='hybrid',limit=12)).items
    # Keep registered statutory anchors even when lexical retrieval favors commentary.
    bases = {hit.span.id:Basis(entry=hit.source,span=hit.span) for hit in hits}
    from .graph import case_rules
    anchors={r['source'] for r in case_rules(hints)['crimes']}
    for doc in docs:
        if doc.entry.ref.id in anchors|{'VIEW_PHONE'}:
            for span in doc.spans:
                bases.setdefault(span.id,Basis(entry=doc.entry,span=span))
    preview = preview or any(b.entry.review.status!='published' for b in bases.values())
    return dict(title=title,teacher_preview=preview,materials=[p.model_dump(mode='json') for p in passages],
        facts=initial,case_hints=hints,evidence=[b.model_dump(mode='json') for b in bases.values()])
