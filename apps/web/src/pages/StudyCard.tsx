import PassageLinks from './PassageLinks';
import { useEffect, useState } from 'react';
import { Alert, Button, Card, Segmented, Space, Tag } from 'antd';
import { Link } from 'react-router-dom';
import { studyApi, type CardData, type Depth, type Evidence, type Pair, type Point } from '../api/study';

export const depths=[{label:'入门',value:'intro'},{label:'复习',value:'review'},{label:'进阶',value:'advanced'}];

function Sources({items}:{items:Evidence[]}) {
  return <div>{items.map(e=><details key={e.span.id}><summary>{e.kind==='statute'?'条文依据':'研究观点'} · {e.title} · v{e.span.source.version}</summary>
    <blockquote>{e.span.text}</blockquote><p>{e.span.locator} · {e.span.id}</p><p>{e.applicability}</p>
    {e.url && <a href={e.url} target="_blank" rel="noreferrer">查看出处</a>}<PassageLinks urls={e.span.urls}/></details>)}</div>;
}

export function KnowledgeCard({card,point,depth,setDepth,choose,base}:{card:CardData;point:Point;depth:Depth;
  setDepth:(d:Depth)=>void;choose:(p:string)=>void;base:string}) {
  return <Card title={card.name} extra={<Tag>{card.review.status==='published'?'已发布':'教师预览'} · v{card.edition}</Tag>}>
    <p>{card.overview}</p><nav className="knowledge-map" aria-label="知识关联"><strong>{card.name}</strong><div><span>知识点</span><Space wrap>
      {card.points.map(p=><Button type={p.id===point.id?'primary':'default'} key={p.id} onClick={()=>choose(p.id)}>{p.title}</Button>)}
    </Space></div><div><span>相近罪名</span>{card.related_crime_ids.map(id=><Link key={id} to={'/learn/'+id+base}>查看 {id}</Link>)}
    </div></nav><h3>{point.title}</h3>
    <Segmented aria-label="讲解深度" value={depth} options={depths} onChange={v=>setDepth(v as Depth)}/>
    <p>{point.levels[depth]}</p><h4>课程观点</h4><p>{point.course_note}</p>
    <Sources items={card.evidence.filter(e=>point.source_ids.includes(e.span.id))}/>
    <details><summary>构成、法定刑与易错点</summary><dl>{Object.entries(card.elements).map(([key,value])=>
      <div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl><p>{card.penalty}</p><p>{card.general}</p><p>{card.pitfall}</p></details>
    <Link to={'/cases/'+card.case_id+'?version='+card.case_version}>关联案例 {card.case_id} · v{card.case_version}</Link>
  </Card>;
}

export function ComparisonPanel({card,user,depth,names}:{card:CardData;user:string;depth:Depth;names:Record<string,string>}) {
  const [other,setOther]=useState(''); const [pair,setPair]=useState<Pair>(); const [error,setError]=useState('');
  useEffect(()=>{
    let active=true; setPair(undefined);setError('');
    if(other) studyApi<Pair>(user,'/comparisons?edition='+card.edition,{crime_ids:[card.ref.id,other],depth},crypto.randomUUID())
      .then(v=>{if(active)setPair(v);}).catch(e=>{if(active)setError(e.message);});
    return ()=>{active=false;};
  },[card.ref.id,card.edition,user,depth,other]);
  return <Card title="相近罪名对比"><Space wrap>{card.related_crime_ids.map(id=>
    <Button key={id} onClick={()=>setOther(id)}>与{names[id]}对比</Button>)}</Space>
    {error && <Alert type="error" title={error}/>}
    {pair && <><p>{pair.answer}</p><table><thead><tr><th>区分问题</th><th>{card.name}</th><th>{names[other]}</th><th>待核实事项</th></tr></thead>
      <tbody>{pair.dimensions.map(d=><tr key={d.title}><th>{d.title}</th><td>{d.sides[card.ref.id]}</td><td>{d.sides[other]}</td>
        <td>{d.check}<Sources items={pair.evidence.filter(e=>d.source_ids.includes(e.span.id))}/></td></tr>)}</tbody></table></>}
  </Card>;
}
