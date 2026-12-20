import {useEffect,useState} from 'react';
import {Button,Card,Checkbox,Input,Space,Tag} from 'antd';
import {Link,useParams,useNavigate} from 'react-router-dom';
import {studyApi,studyCommand} from '../api/study';
import {useIdentity} from '../identity';
import {ExportButtons} from './ExportButtons';
type Item={criterion_id:string;observed:boolean;level:number|null;event_ids:string[];reason:string;improvement:string};
type Eval={evaluation_id:string;engine:string;reason:string;reviewer:string|null;items:Item[];total:number|null;coverage:number;rubric:{id:string;version:number};criteria:{id:string;title:string;weight:number;anchors:Record<string,string>}[]};
type Snap={recommendations:{criterion:string;title:string;url:string}[];title:string;owner:string;status:string;role:string|null;events:{id:string;turn:number;role:string;text:string;issue:string;student:boolean;material_id:string|null}[];materials:Record<string,string>;checkpoints:Record<string,string>;evaluations:Eval[];comparison:null|{inherited_turns:number;same_conditions:boolean;before:number|null;after:number|null;before_coverage:number;after_coverage:number;parent:string}};
const names:Record<string,string>={judge:'法官',witness:'证人',prosecutor:'控方',defender:'辩方'};
export default function Reviews(){
 const {userId,identity}=useIdentity(),{id}=useParams(),nav=useNavigate();
 const [list,setList]=useState<{id:string;owner:string;title:string}[]>([]),[v,setV]=useState<Snap>(),[err,error]=useState(''),[busy,setBusy]=useState(false);
 const [criterion,setCriterion]=useState(''),[level,setLevel]=useState('2'),[ids,setIds]=useState<string[]>([]),[reason,setReason]=useState(''),[reload,refresh]=useState(0);
 useEffect(()=>{let active=true;setV(undefined);error('');
   (id?studyApi<Snap>(userId,'/trials/'+id+'/review').then(x=>{if(active)setV(x);}):studyApi<typeof list>(userId,'/review-sessions').then(x=>{if(active)setList(x);}))
    .catch(e=>{if(active)error(String(e));});return ()=>{active=false;};},[id,userId,reload]);
 async function act(path:string,body:object,fork=false){setBusy(true);error('');try{const r=await studyCommand(userId)<{session_id?:string}>(path,body);
   if(fork)nav('/courtroom/'+r.session_id);else refresh(i=>i+1);}catch(e){error(String(e));}finally{setBusy(false);}}
 const latest=v?.evaluations.at(-1);
 return <section className="study-page"><h1>训练复盘</h1>{err&&<p role="alert">{err}</p>}
 {!id&&<Card title="已完成的庭审">{list.length?list.map(x=><p key={x.id}><Link to={'/reviews/'+x.id}>{x.title}</Link> · {x.owner}</p>):<Link to="/courtroom">进入模拟法庭</Link>}</Card>}
 {v&&<><Link to="/reviews">全部复盘</Link><Card title={v.title}><p>{v.role?'学生'+names[v.role]:'旁观总结'} · {v.owner} · {v.events.length} 轮</p>
 {!v.role&&<p>本次为旁观训练，可沿争点检查各方陈述与所引证据。</p>}
 {v.role&&!latest&&v.status==='completed'&&<Space><Button disabled={busy} onClick={()=>void act('/trials/'+id+'/evaluate',{})}>生成规则初评</Button><Button disabled={busy} onClick={()=>void act('/trials/'+id+'/evaluate?model=true',{})}>使用模型评分</Button></Space>}
 {v.status==='completed'&&<ExportButtons id={id!} kind="review"/>}</Card>
 {v.evaluations.map((a,i)=><Card key={a.evaluation_id} title={'评价 v'+(i+1)+' · '+a.engine}><p>总分 {a.total??'未观察'} · 覆盖 {Math.round(a.coverage*100)}% · {a.rubric.id} v{a.rubric.version}</p><p>{a.reviewer} {a.reason}</p>
 {a.items.map(item=><section key={item.criterion_id}><h4>{a.criteria.find(c=>c.id===item.criterion_id)?.title} · {item.level??'未观察'}</h4><p>{item.reason} {item.improvement}</p>
 {item.event_ids.map(e=><a key={e} href={'#turn-'+e}> 第{v.events.find(x=>x.id===e)?.turn}轮发言 </a>)}</section>)}</Card>)}
 {latest&&identity?.role==='teacher'&&<Card title="追加教师修订"><label>评价维度 <select value={criterion} onChange={e=>{setCriterion(e.target.value);setIds([]);}}><option value="">请选择</option>{latest.criteria.map(c=><option key={c.id} value={c.id}>{c.title}</option>)}</select></label>
 <label> 等级 <select value={level} onChange={e=>setLevel(e.target.value)}>{['未观察','0','1','2','3','4'].map(s=><option key={s}>{s}</option>)}</select></label>
 <p>{latest.criteria.find(c=>c.id===criterion)?.anchors[level]}</p><Checkbox.Group value={ids} options={v.events.filter(e=>e.student).map(e=>({label:'第'+e.turn+'轮',value:e.id}))} onChange={x=>setIds(x.map(String))}/>
 <Input aria-label="修订依据" value={reason} onChange={e=>setReason(e.target.value)} placeholder="说明证据与改分理由"/>
 <Button disabled={busy||!criterion||!reason.trim()||(level!=='未观察'&&!ids.length)} onClick={()=>void act('/evaluations/'+latest.evaluation_id+'/corrections',{expected_evaluation_id:latest.evaluation_id,reason,
 items:latest.items.map(i=>i.criterion_id===criterion?{...i,reason,observed:level!=='未观察',level:level==='未观察'?null:Number(level),event_ids:level==='未观察'?[]:ids}:i)})}>保存修订</Button></Card>}
 {v.recommendations.length>0&&<Card title="按本次表现复习">{v.recommendations.map(x=><p key={x.criterion+x.url}>{latest?.criteria.find(c=>c.id===x.criterion)?.title}　<Link to={x.url}>{x.title} · 再次练习</Link></p>)}</Card>}
 {v.comparison&&<Card title="重练比较"><Link to={'/reviews/'+v.comparison.parent}>原庭审</Link><p>{v.comparison.same_conditions?'席位、材料与量表相同':'比较条件有变化'} · 沿用原庭审前 {v.comparison.inherited_turns} 轮 · 原分 {v.comparison.before??'未观察'} / 本次 {v.comparison.after??'未观察'} · 覆盖率 {v.comparison.before_coverage} / {v.comparison.after_coverage}</p></Card>}
 <Card title="逐轮回放">{v.events.map(e=><section id={'turn-'+e.id} key={e.id}><h4>第 {e.turn} 轮 · {names[e.role]}　<Tag>{e.issue}</Tag></h4><p>{e.text}</p>{e.material_id&&<details><summary>{e.material_id}</summary>{v.materials[e.material_id]}</details>}
 {v.owner===userId&&v.checkpoints[e.turn]&&<Button size="small" disabled={busy} onClick={()=>void act('/trials/'+id+'/forks',{checkpoint_id:v.checkpoints[e.turn],reason:'从第'+e.turn+'轮后重练'},true)}>从此轮后重练</Button>}</section>)}</Card><Link to="/learning">查看练习反馈与复习建议</Link></>}</section>;
}
