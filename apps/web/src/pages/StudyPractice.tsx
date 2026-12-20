import { useEffect, useState } from 'react';
import { Alert, Button, Card, Input, Radio, Space } from 'antd';
import { Link } from 'react-router-dom';
import { studyApi, studyCommand, type CardData, type Depth, type Progress, type Feedback } from '../api/study';

export function Tutor({card,user,point,depth,resume}:{card:CardData;user:string;point:string;depth:Depth;resume:string|null}) {
  const [question,setQuestion]=useState(card.questions[point]);
  const [mode,setMode]=useState('guided'); const [reply,setReply]=useState('');
  const [state,setState]=useState<Progress>(); const [error,setError]=useState(''); const [busy,setBusy]=useState(false);
  const key=['study',user,card.edition,card.ref.id,point].join('/');
  const send=studyCommand(user);
  useEffect(()=>{
    let active=true;const id=resume || sessionStorage.getItem(key);
    if(id) studyApi<Progress>(user,'/study/'+id).then(v=>{
      if(active && v.crime_id===card.ref.id && v.edition===card.edition){setState(v);setQuestion(v.question);setMode(v.mode);}
    }).catch(e=>{if(active)setError(e.message);});
    return ()=>{active=false;};
  },[key,user,resume,card.ref.id,card.edition]);
  async function run(action:'start'|'hint'|'reveal') {
    setBusy(true);setError('');
    try {
      const value=action==='start' ? await send<Progress>('/study',{crime_id:card.ref.id,edition:card.edition,depth,question,mode})
        : await send<Progress>('/study/'+state!.session_id+'/steps',{action,expected_step:state!.step,reply:reply.trim()||null});
      setState(value);setReply('');sessionStorage.setItem(key,value.session_id);
    } catch(e){setError(e instanceof Error?e.message:'问答失败');}
    finally{setBusy(false);}
  }
  return <Card title="引导问答">{error && <Alert type="warning" title={error}/>}
    <label>我的问题<Input.TextArea maxLength={2000} value={question} onChange={e=>setQuestion(e.target.value)}/></label>
    <Space wrap><Radio.Group value={mode} onChange={e=>setMode(e.target.value)} options={[
      {value:'guided',label:'教学提示'},{value:'direct',label:'直接讲解'}]}/>
      <Button type="primary" disabled={busy||!question.trim()} onClick={()=>void run('start')}>开始问答</Button></Space>
    {state && <section aria-live="polite"><h3>{state.revealed?'已揭示解释':'提示 '+state.step+' / '+state.total}</h3>
      <p>{state.question}</p>{state.dialogue.map((turn,i)=><div key={i}>{turn.reply && <p>我的思考　{turn.reply}</p>}<blockquote>{turn.answer}</blockquote></div>)}
      {!state.revealed && <><label>我的思考<Input.TextArea maxLength={2000} value={reply} onChange={e=>setReply(e.target.value)}/></label>
        <Space><Button disabled={busy||state.step>=state.total} onClick={()=>void run('hint')}>下一条提示</Button>
          <Button disabled={busy} onClick={()=>void run('reveal')}>揭示解释</Button></Space></>}
    </section>}
  </Card>;
}

export function Practice({card,user,choose}:{card:CardData;user:string;choose:(p:string)=>void}) {
  const [id,setId]=useState(card.exercises[0].id);
  const item=card.exercises.find(e=>e.id===id)!;
  const [answer,setAnswer]=useState('');const [result,setResult]=useState<Feedback>();const [error,setError]=useState('');const [busy,setBusy]=useState(false);
  const send=studyCommand(user);
  async function submit(){
    setBusy(true);setError('');
    try{setResult(await send<Feedback>('/exercises/attempts',{exercise:{id,version:card.edition},answer}));}
    catch(e){setError(e instanceof Error?e.message:'提交失败');}finally{setBusy(false);}
  }
  return <Card title="随堂练习"><label>选择题目<select value={id} disabled={busy} onChange={e=>{
    setId(e.target.value);setAnswer('');setResult(undefined);setError('');
  }}>{card.exercises.map((e,i)=><option key={e.id} value={e.id}>{i+1} · {{choice:'事实辨识',source:'依据检索',argument:'简短论证'}[e.kind]}</option>)}</select></label>
    <h3>{item.prompt}</h3>
    {item.kind==='choice'?<Radio.Group value={answer} disabled={!!result||busy} onChange={e=>setAnswer(e.target.value)}
      options={item.choices}/>:<label>我的作答<Input.TextArea value={answer} disabled={!!result||busy} maxLength={4000} onChange={e=>setAnswer(e.target.value)}/></label>}
    <p><Button type="primary" disabled={busy||!answer.trim()||!!result} onClick={()=>void submit()}>提交作答</Button></p>
    {error && <Alert type="error" title={error}/>}
    {result && <section aria-live="polite"><h3>作答反馈</h3><p>{result.feedback}</p><p>原回答　{result.answer}</p>
      <p>参考　{result.reference}</p><ul>{result.criteria.map(c=><li key={c}>{c}</li>)}</ul><Space wrap>
        <Button onClick={()=>choose(result.knowledge_ids[0])}>回看对应知识点</Button><Link to="/learning">我的学习记录</Link>
        <Button onClick={()=>{setResult(undefined);setAnswer('');}}>重新作答</Button></Space></section>}
  </Card>;
}
