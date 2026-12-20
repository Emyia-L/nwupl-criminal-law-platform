import PassageLinks from './PassageLinks';
import { useState } from 'react';
import { Button, Card, Drawer, Tag } from 'antd';
import { label, type Element, type Passage, type Report } from '../api/analysis';

function Notes({title,items}:{title:string;items:string[]}) {
  return items.length ? <section><h4>{title}</h4><ul>{items.map((s,i)=><li key={i}>{s}</li>)}</ul></section> : null;
}

export default function AnalysisReport({report,materials}:{report:Report;materials:Passage[]}) {
  const [source,setSource]=useState('');
  const [fact,setFact]=useState('');
  const evidence=report.evidence.find(b=>b.span.id===source);
  const selected=report.facts.find(f=>f.id===fact);
  function elements(items:Element[]) {
    return items.map(e=><section className="analysis-element" key={e.name}>
      <h4>{e.name} <Tag>{label(e.state)}</Tag></h4><p>{e.explanation}</p>
      {e.fact_ids.map(id=><Button size="small" key={id} onClick={()=>setFact(id)}>事实 {id}</Button>)}
      {e.citations.map((c,i)=><Button size="small" key={i} onClick={()=>setSource(c.span_id)}>依据 {c.span_id} · {label(c.existence)} · 论点{label(c.support)}</Button>)}
    </section>);
  }
  return <><Card title={'分析报告 v'+report.ref.version}><p>{label(report.framework)} · {label(report.engine)} · {report.model_name}</p>
    {!report.candidates.length && <p>本轮材料未匹配课程已覆盖的候选罪名。</p>}
    {report.candidates.length>1&&<section><h3>候选路径对照</h3><dl>{report.candidates.map(p=><div key={p.crime_id}>
      <dt>{label(p.crime_id)}</dt><dd>{p.conclusion}<br/>{p.counterarguments[0]}</dd></div>)}</dl></section>}
    {report.candidates.map(p=><section key={p.crime_id}><h3>{label(p.crime_id)}</h3>{elements(p.elements)}
      <Notes title="反向因素与替代解释" items={p.counterarguments}/><p><strong>条件式结论　</strong>{p.conclusion}</p>
      <Notes title="相关总则检查" items={p.general_part_checks}/></section>)}
    <h3>总则问题</h3>{elements(report.general_issues)}
    <Notes title="待核实事项" items={report.unresolved}/><Notes title="分析假设" items={report.assumptions}/>
    <Notes title="结论限制" items={report.limits}/>
    <section><h3>修订比较</h3><p>{report.parent_version?'对照 v'+report.parent_version:'初版'} · {report.reason}</p>
    {report.fact_changes.map(c=><p key={c.id}><b>{c.id}</b>　{c.before?label(c.before.status)+' · '+c.before.text:'（新增）'} → {c.after?label(c.after.status)+' · '+c.after.text:'（移除）'}</p>)}
    <Notes title="变化说明" items={report.changes}/></section>
    <details><summary>本版检索依据（{report.evidence.length}）</summary>{report.evidence.map(b=><p key={b.span.id}><Button onClick={()=>setSource(b.span.id)}>{b.entry.title} · {b.span.locator}</Button></p>)}</details>
  </Card><Drawer title="引用原文" open={!!evidence} onClose={()=>setSource('')}>
    {evidence&&<><h3>{evidence.entry.title}</h3><p>{evidence.span.source.id} · v{evidence.span.source.version} · {evidence.span.locator}</p>
      <Tag>{label(evidence.entry.review.status)}</Tag><blockquote>{evidence.span.text}</blockquote><PassageLinks urls={evidence.span.urls}/><p>{evidence.entry.note}</p>
      {evidence.entry.provenance && /^https?:\/\//.test(evidence.entry.provenance)&&<a href={evidence.entry.provenance} target="_blank" rel="noreferrer">查看登记来源</a>}</>}
  </Drawer><Drawer title="事实与原材料" open={!!selected} onClose={()=>setFact('')}>{selected&&<><p>{label(selected.status)} · {selected.text}</p>
    {materials.filter(m=>selected.material_ids.includes(m.id)).map(m=><section key={m.id}><h4>{m.title} · {m.locator}</h4><blockquote>{m.text}</blockquote></section>)}</>}</Drawer></>;
}
