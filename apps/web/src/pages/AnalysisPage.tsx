import { useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { Alert, Button, Card, Input, Space, Spin, Tag } from 'antd';
import { useIdentity } from '../identity';
import { studyApi, studyCommand } from '../api/study';
import { readEvents } from '../api/interaction';
import { label, type Fact, type View } from '../api/analysis';
import {ExportButtons} from './ExportButtons';
import AnalysisReport from './AnalysisReport';
import ExternalCaseFetch from './ExternalCaseFetch';
import './analysis.css';

const message=(e:unknown)=>e instanceof Error?e.message:'读取失败。';

function Start() {
  return <ExternalCaseFetch />;
}

function Editor({v,send,busy}:{v:View;send:(route:string,body:Record<string,unknown>)=>Promise<void>;busy:boolean}) {
  const [facts,setFacts]=useState<Fact[]>(v.facts),[reason,setReason]=useState('');
  const modified=JSON.stringify(facts)!==JSON.stringify(v.facts);
  const update=(i:number,change:Partial<Fact>)=>setFacts(old=>old.map((f,n)=>n===i?{...f,...change}:f));
  return <Card title="事实核对与修订">{facts.map((f,i)=><section className="analysis-element" key={f.id}>
    <Space wrap><b>{f.id}</b><select aria-label={f.id+' 分类'} value={f.status} onChange={e=>update(i,{status:e.target.value})}>
      {['explicit','disputed','missing','user_supplement','hypothesis'].map(s=><option key={s} value={s}>{label(s)}</option>)}</select>
    <Button size="small" onClick={()=>setFacts(old=>old.filter(item=>item.id!==f.id))}>移除</Button></Space>
    <Input.TextArea aria-label={f.id+' 内容'} value={f.text} autoSize onChange={e=>update(i,{text:e.target.value,status:'user_supplement'})}/>
    {f.material_ids.map(id=>{const m=v.materials.find(x=>x.id===id);return m&&<details key={id}><summary>{m.title} · {m.locator}</summary><blockquote>{m.text}</blockquote></details>;})}
    </section>)}
    <Button onClick={()=>setFacts(old=>[...old,{id:'F.'+crypto.randomUUID(),text:'',status:'user_supplement',material_ids:[]}])}>添加事实</Button>
    {modified&&<label>修订理由<Input value={reason} onChange={e=>setReason(e.target.value)}/></label>}
    <p><Space>{modified?<Button type="primary" disabled={busy||!reason.trim()||!facts.length||facts.some(f=>!f.text.trim())}
      onClick={()=>void send('revisions',{facts,reason})}>保存修订并分析</Button>:v.stage==='confirm'&&<Button type="primary" disabled={busy}
      onClick={()=>void send('inputs',{answers:{confirm:'已核对'}})}>确认事实</Button>}</Space></p></Card>;
}

function Session({id,user,version}:{id:string;user:string;version:string|null}) {
  const [v,setView]=useState<View>(),[error,setError]=useState(''),[busy,setBusy]=useState(false),[reload,refresh]=useState(0);
  const [answer,setAnswer]=useState('');
  const base='/analyses/'+id;
  useEffect(()=>{let active=true;
    async function read(){try{const snap=await studyApi<View>(user,base+(version?'?version='+encodeURIComponent(version):''));
      if(active){setView(snap);setError('');}}
      catch(e){if(active)setError(message(e));}}
    void read();return ()=>{active=false;};
  },[base,user,version,reload]);
  useEffect(()=>{
    if(!v||version||!['running','paused','waiting_input'].includes(v.session.status))return;
    const controller=new AbortController();
    let timer:ReturnType<typeof setTimeout>;
    const renew=()=>{if(!controller.signal.aborted)timer=setTimeout(()=>refresh(n=>n+1),1000);};
    readEvents('/api/v1'+base+'/events',user,v.cursor,controller.signal,async event=>{
      if(event.revision>v.session.revision&&!controller.signal.aborted){
        controller.abort();
        refresh(n=>n+1);
      }
    }).then(renew,renew);
    return ()=>{controller.abort();clearTimeout(timer);};
  },[base,user,version,v]);
  async function send(route:string,body:Record<string,unknown>){if(!v)return;setBusy(true);setError('');
    try{await studyCommand(user)(base+'/'+route,{...body,expected_revision:v.session.revision});setAnswer('');refresh(n=>n+1);}
    catch(e){setError(message(e));}finally{setBusy(false);}}
  const status=v?.session.status;
  return <><Link to="/analysis">返回我的分析</Link>{error&&<Alert type="error" title={error} action={<Button onClick={()=>refresh(n=>n+1)}>刷新</Button>}/>}
    {!v&&!error&&<Spin/>}{v&&<><Card title={v.title}><Space wrap><Tag>{version?'历史版本 v'+version:label(v.session.status)}</Tag><Tag>{label(v.framework)}</Tag>
    {!version&&<Tag>{label(v.engine)}</Tag>}</Space>
    <p>{v.manifest.case.id===id?'个人案例材料':'案例 '+v.manifest.case.id+' · v'+v.manifest.case.version}　·　分析规则 v{v.manifest.prompt.version}</p>
    {!version&&<p role="status">{v.message}</p>}
    <Space wrap>{v.versions.map(n=><Link key={n} to={'/analysis/'+id+'?version='+n}>报告 v{n}</Link>)}{version&&<Link to={'/analysis/'+id}>回到当前会话</Link>}</Space>
    {!version&&<p><Space wrap>{[['pause','暂停',status==='running'||status==='waiting_input'],['continue','继续',status==='paused'],
      ['retry','重试当前步骤',status==='failed'||status==='running'],['use_local','使用本地框架继续',v.engine==='model'&&(status==='failed'||status==='running')],
      ['cancel','取消分析',status!=='completed'&&status!=='cancelled']].map(([op,name,show])=>show&&<Button key={String(op)} disabled={busy}
        onClick={()=>void send('control',{operation:op})}>{name}</Button>)}</Space></p>}</Card>
    {!version&&status==='waiting_input'&&v.stage==='question'&&v.questions.map(q=><Card key={q.id} title="关键缺口"><p>正在核对的候选罪名　{v.candidate_ids.map(label).join('、')}</p><label>{q.prompt}
      <Input.TextArea value={answer} onChange={e=>setAnswer(e.target.value)}/></label><Space wrap><Button type="primary" disabled={busy||!answer.trim()}
      onClick={()=>void send('inputs',{answers:{[q.id]:answer}})}>补充并继续</Button><Button disabled={busy}
      onClick={()=>void send('inputs',{answers:{},cannot_answer:[q.id]})}>暂时无法补充</Button></Space></Card>)}
    {v.result&&v.manifest.case.id!==id&&<Link to={'/courtroom?analysis='+id+'&version='+v.result.ref.version}>选择事实进入模拟法庭</Link>}
    {v.result&&<ExportButtons id={id} kind="analysis" version={v.result.ref.version}/>}
    {v.result&&<AnalysisReport key={v.result.ref.version} report={v.result} materials={v.materials}/>}
    {!version&&((status==='waiting_input'&&v.stage==='confirm')||status==='completed')&&<Editor key={v.session.revision} v={v} send={send} busy={busy}/>}
    {version&&v.result&&<Card title="本版事实表">{v.facts.map(f=><section key={f.id}><p>{f.id} · {label(f.status)} · {f.text}</p>
      {v.materials.filter(m=>f.material_ids.includes(m.id)).map(m=><details key={m.id}><summary>{m.title} · {m.locator}</summary><blockquote>{m.text}</blockquote></details>)}</section>)}</Card>}</>}</>;
}

export default function AnalysisPage(){
  const {userId}=useIdentity(),{analysisId}=useParams();const [params]=useSearchParams();const version=params.get('version');
  const valid=analysisId&&/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(analysisId);
  return <section className="study-page analysis-page"><h1>案例分析</h1>{!analysisId?<Start />:valid&&(!version||/^[1-9][0-9]*$/.test(version))?
    <Session key={analysisId+':'+version} user={userId} id={analysisId} version={version}/>:<p>分析会话地址无效。 <Link to="/analysis">返回案例分析</Link></p>}</section>;
}
