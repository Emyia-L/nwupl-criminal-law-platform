"""Persist one checkpoint per graph boundary. Workers publish by revision and generation."""
from uuid import uuid4

from sqlalchemy import select
from contracts.analysis import CaseView, Report
from contracts.api import SessionView
from contracts.models import Accepted, Fact, Manifest, VersionRef
from ..errors import ApiFailure
from ..interaction.service import SessionService
from ..runtime.config import RuntimeFailure
from ..runtime.records import RunContext
from ..storage.models import AnalysisSessionRecord, AnalysisRevisionRecord, InteractionSession, LearningRecordRow
from .graph import case_rules, build_graph, plain
from .materials import prepare


class AnalysisService(SessionService):
    channel_kind='analysis'

    def __init__(self, database, settings, runtime, recorder):
        super().__init__(database,settings)
        self.runtime,self.recorder=runtime,recorder

    async def _owned(self,session,id,user,lock=False):
        row=await super()._owned(session,id,user,lock)
        if row.kind!='analysis' or (row.state.get('teacher_preview') and not user.teacher):
            raise ApiFailure('NOT_FOUND',404,'未找到可访问的分析会话。')
        return row

    def _accepted(self,row):
        return Accepted(session_id=row.id,status=row.status,revision=row.revision,events_url=f'/api/v1/analyses/{row.id}/events')

    async def sync(self,session,row):
        domain=await session.get(AnalysisSessionRecord,row.id)
        domain.status,domain.revision,domain.generation=row.status,row.revision,row.generation
        domain.pending_question_ids=[q['id'] for q in row.pending_questions]
        domain.checkpoint_id=f'{row.state["stage"]}.{row.revision}'
        domain.manifest=row.state['manifest']

    async def create(self,user_id,key,body):
        payload=plain(body)
        async with self.database.transaction() as session:
            user=await self._user(session,user_id)
            op='analysis.create'
            replay=await self._replay(session,user,op,key,payload)
            if replay:
                return replay,None
            data=await prepare(session,user,body)
            rules=case_rules(data['case_hints'])
            ident=uuid4()
            case=body.case or VersionRef(id=str(ident),version=1)
            refs=[b['span']['source'] for b in data['evidence']]
            model=self.runtime.config.model if body.engine=='model' and self.runtime else body.engine
            manifest=Manifest(case=case,sources=[r for i,r in enumerate(refs) if r not in refs[:i]],
                              prompt=VersionRef(id='case.analysis' if rules['version']==2 else 'property.analysis',version=rules['version']),model=model)
            state=dict(**data,mode=body.mode,engine=body.engine,framework=body.framework,rules=rules,
                answers={},next_version=1,report_id='AR.'+ident.hex,reason='初次分析',manifest=plain(manifest),
                stage='extract',job='extract',model_name=model,message='正在提取带有材料位置的事实。')
            domain=AnalysisSessionRecord(id=ident,owner_id=user.id,case_id=body.case.id if body.case else None,
                case_version=body.case.version if body.case else None,manifest=plain(manifest))
            session.add(domain)
            await session.flush()
            row=InteractionSession(id=ident,analysis_id=ident,kind='analysis',owner_id=user.id,label=data['title'][:200],
                status='running',revision=1,generation=1,access_version=1,next_sequence=1,pending_questions=[],state=state)
            session.add(row)
            await session.flush()
            await self.sync(session,row)
            self.append_event(session,row,'status.changed',state['message'])
            return self._command(session,row,user,op,key,payload),row.generation

    async def snapshot_analysis(self,user_id,id,version=None):
        async with self.database.transaction() as session:
            user=await self._user(session,user_id)
            row=await self._owned(session,id,user,lock=True)
            d=row.state
            revisions=(await session.scalars(select(AnalysisRevisionRecord.version).where(
                AnalysisRevisionRecord.session_id==id).order_by(AnalysisRevisionRecord.version))).all()
            number=version if version is not None else (revisions[-1] if revisions else None)
            report=None
            if number is not None:
                record=await session.get(AnalysisRevisionRecord,(d['report_id'],number))
                if not record or record.session_id!=id:
                    raise ApiFailure('NOT_FOUND',404,'该会话没有指定报告版本。')
                report=Report.model_validate(record.payload)
            return CaseView(session=SessionView(session_id=id,kind='analysis',case=d['manifest']['case'],
                revision=row.revision,status=row.status,pending_question_ids=[q['id'] for q in row.pending_questions]),
                result=report,title=row.label,stage=d['stage'],engine=report.engine if version else d['engine'],
                framework=report.framework if version else d['framework'],manifest=(report.manifest if version else None) or d['manifest'],
                candidate_ids=[p.crime_id for p in report.candidates] if version else d.get('candidate_ids',[]),
                facts=report.facts if version is not None else d['facts'],questions=row.pending_questions,
                materials=[p for p in d['materials'] if version is None or p['id'] in report.material_refs],
                versions=revisions,message=d['message'],cursor=self._cursor(session,row,user,row.next_sequence-1))

    @staticmethod
    def edit(d,body):
        sources={p['id']:p['text'] for p in d['materials']}
        if len(body.facts)>500 or len({f.id for f in body.facts})!=len(body.facts):
            raise ApiFailure('VALIDATION_ERROR',422,'请使用不重复的事实编号，最多 500 项。')
        originals={f['id']:f for f in d['facts']}
        for f in body.facts:
            if set(f.material_ids)-sources.keys():
                raise ApiFailure('UNKNOWN_REFERENCE',422,'事实引用了本会话之外的材料。')
            if f.status=='explicit' and plain(f)!=originals.get(f.id) and not any(f.text in sources[i] for i in f.material_ids):
                raise ApiFailure('VALIDATION_ERROR',422,'原文明示事实须逐字匹配材料；改写请标为人工补充。')
        d.update(facts=[plain(f) for f in body.facts],reason=body.reason)

    async def mutate(self,user_id,id,key,body,action):
        payload=plain(body)
        async with self.database.transaction() as session:
            user=await self._user(session,user_id)
            op=f'analysis.{id}.{action}'
            replay=await self._replay(session,user,op,key,payload)
            if replay:
                return replay,None
            row=await self._owned(session,id,user,lock=True)
            self._revision(row,body.expected_revision)
            d=dict(row.state)
            if action=='control':
                self.control(row,d,body.operation)
            elif action=='revise':
                if row.status not in ('waiting_input','completed'):
                    raise ApiFailure('INVALID_STATE',409,'当前步骤不能修订事实。')
                self.edit(d,body)
                d['job']='plan' if d['next_version']==1 else 'assess'
                if d['next_version']>1:
                    d['answers']={}
                row.status='running'
            else:
                if row.status!='waiting_input':
                    raise ApiFailure('INVALID_STATE',409,'当前步骤没有待答问题。')
                pending={q['id'] for q in row.pending_questions}
                if set(body.answers)|set(body.cannot_answer)!=pending or len(set(body.cannot_answer))!=len(body.cannot_answer):
                    raise ApiFailure('UNKNOWN_REFERENCE',422,'请回应当前显示的待答问题。')
                if d['stage']=='confirm' and body.cannot_answer:
                    raise ApiFailure('VALIDATION_ERROR',422,'请先核对事实表。')
                d['job']='plan'
                if d['stage']=='question':
                    answers=dict(d['answers'])
                    for q in row.pending_questions:
                        answer=body.answers.get(q['id'])
                        answers[q['id']]=answer or '暂时无法补充'
                        if answer:
                            mid='reply.'+uuid4().hex
                            d['materials']=[*d['materials'],dict(id=mid,title='人工补充',locator=q['prompt'],text=answer)]
                            d['facts']=[*d['facts'],plain(Fact(id='F.'+uuid4().hex,text=answer,status='user_supplement',material_ids=[mid]))]
                    d['answers']=answers
                    if body.cannot_answer:
                        d['job']='assess'
                row.status='running'
            row.revision+=1
            row.generation+=1
            if row.status=='running':
                row.pending_questions=[]
                d['stage']=d['job']
                d['message']='正在执行分析步骤。'
            row.state=d
            await self.sync(session,row)
            self.append_event(session,row,'status.changed',d['message'])
            return self._command(session,row,user,op,key,payload),row.generation if row.status=='running' else None

    def control(self,row,d,op):
        if op=='cancel' and row.status not in ('completed','cancelled'):
            row.status='cancelled'
            row.pending_questions=[]
            d['message']='分析已取消。'
        elif op=='pause' and row.status in ('running','waiting_input'):
            d['resume_status']=row.status
            row.status='paused'
            d['message']='分析已暂停。'
        elif op=='continue' and row.status=='paused':
            row.status=d['resume_status']
            d['message']='分析已继续。'
        elif op in ('retry','use_local') and row.status in ('failed','running'):
            if op=='use_local':
                d['engine']=d['model_name']='local'
                d['manifest']={**d['manifest'],'model':'local'}
            row.status='running'
        else:
            raise ApiFailure('INVALID_STATE',409,'当前状态不支持此操作。')

    async def work(self,user_id,id,generation):
        async with self.database.transaction() as session:
            user=await self._user(session,user_id)
            row=await self._owned(session,id,user)
            if row.status!='running' or row.generation!=generation:
                return
            d=dict(row.state)
            revision=row.revision
            if d['next_version']>1:
                previous=await session.get(AnalysisRevisionRecord,(d['report_id'],d['next_version']-1))
                d['previous']=previous.payload
        context=RunContext(owner_id=user_id,session_id=id,input_versions=tuple([VersionRef.model_validate(d['manifest']['case']),
            *(VersionRef.model_validate(r) for r in d['manifest']['sources'])]))
        async def run(child):
            return await build_graph(self.runtime,child).ainvoke(dict(data=d,facts=d['facts'],phase=d['job']))
        error=None
        try:
            output=await self.recorder.workflow(context=context,engine='langgraph',operation='analysis.'+d['job'],
                inputs={'revision':revision,'facts':d['facts'],'materials':d['materials']},action=run)
        except RuntimeFailure as exc:
            error=exc.code
        async with self.database.transaction() as session:
            user=await self._user(session,user_id)
            row=await self._owned(session,id,user,lock=True)
            if row.status!='running' or row.revision!=revision or row.generation!=generation:
                return
            state=dict(row.state)
            row.revision+=1
            if error:
                row.status='failed'
                state['message']=f'步骤未完成（{error}）。可以重试或使用本地教学框架继续。'
                event='run.failed'
            elif d['job']=='extract':
                row.status='waiting_input'
                state.update(stage='confirm',facts=output['facts'],message='请核对事实分类和原文位置。')
                row.pending_questions=[dict(id='confirm',prompt=state['message'])]
                event='input.required'
            elif 'report' not in output:
                row.status='waiting_input'
                state.update(stage='question',candidate_ids=output['paths'],message=output['gaps'][0]['prompt'])
                row.pending_questions=[{k:output['gaps'][0][k] for k in ('id','prompt')}]
                event='input.required'
            else:
                report=output['report']
                number=state['next_version']
                session.add(AnalysisRevisionRecord(id=state['report_id'],version=number,session_id=id,
                    parent_id=state['report_id'] if number>1 else None,parent_version=number-1 if number>1 else None,payload=report))
                domain=await session.get(AnalysisSessionRecord,id)
                session.add(LearningRecordRow(owner_id=user.id,activity='analysis',target_kind='case' if domain.case_id else None,
                    target_id=domain.case_id or str(id),target_version=domain.case_version or 1,analysis_id=id,
                    payload=dict(prompt=f'{row.label} · 分析报告 v{number}',report_version=number,teacher_preview=state['teacher_preview'])))
                state.update(stage='report',next_version=number+1,message=f'已保存报告 v{number}。')
                row.pending_questions=[]
                row.status='completed'
                event='analysis.updated'
            row.state=state
            await self.sync(session,row)
            self.append_event(session,row,event,state['message'])
            if row.status=='completed':
                self.append_event(session,row,'run.completed',state['message'])
