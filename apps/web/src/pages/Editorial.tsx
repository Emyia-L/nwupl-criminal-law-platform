import {useState} from 'react';
import {Button,Card,Input,Space} from 'antd';
import {studyApi,studyCommand} from '../api/study';
import {useIdentity} from '../identity';

export default function Editorial(){
 const {userId}=useIdentity();
 const [kind,setKind]=useState('case'),[id,setId]=useState('C001'),[version,setVersion]=useState(1),[note,setNote]=useState(''),[raw,setRaw]=useState(''),[message,msg]=useState(''),[busy,setBusy]=useState(false);
 const examples:Record<string,string>={source:'CL264',case:'C001',trial_package:'C001.trial',role_card:'C001.witness',rubric:'RUBRIC.defender',crime:'CR01',course:'2'};
 async function run(action:string){setBusy(true);msg('');try{
   const send=studyCommand(userId);
   if(kind==='course'){
     if(action==='read'){const v=await studyApi<{pack:object}>(userId,'/study-editions/'+version+'/review');setRaw(JSON.stringify(v.pack,null,2));}
     if(action==='save'){const data={...JSON.parse(raw),version:version+1};await send('/admin/course-editions',data);setVersion(data.version);msg('已保存新版课程草稿。');}
     if(action==='publish'){const v=await studyApi<{checksum:string}>(userId,'/study-editions/'+version+'/review');await send('/study-editions/'+version+'/release',{checksum:v.checksum});msg('课程已发布。');}
   }else if(action==='read'){
     if(kind==='role_card'){const parts=id.split('.');setRaw(JSON.stringify({case:{id:parts[0],version:1},role:parts.at(-1),instructions:'填写新版席位指令',private_materials:[],may_invent_facts:false},null,2));}
     else {const x=await studyApi<{content:object}>(userId,'/admin/content/'+encodeURIComponent(id)+'?kind='+kind+'&version='+version);setRaw(JSON.stringify(x.content,null,2));}
   }else if(action==='save'){
      const result=await send<{ref:{version:number}}>('/admin/content',{expected_version:version,content:JSON.parse(raw)});setVersion(result.ref.version);msg('已另存草稿 v'+result.ref.version);
   }else{await send('/admin/content/'+encodeURIComponent(id)+'/publish?kind='+kind,{expected_version:version,review_note:note});msg('已发布审核版本。');}
 }catch(e){msg(String(e));}finally{setBusy(false);}}
 return <Card title="编辑与审核发布"><Space wrap><label>资料类型 <select value={kind} onChange={e=>{setKind(e.target.value);setId(examples[e.target.value]);setVersion(e.target.value==='course'?2:1);setRaw('');msg('');}}>
 {Object.entries({source:'法源',case:'案例',crime:'罪名',course:'课程知识卡与练习',trial_package:'庭审包',role_card:'角色卡',rubric:'评分量表'}).map(([v,t])=><option key={v} value={v}>{t}</option>)}</select></label>
 <label>资料编号 <input value={id} onChange={e=>{setId(e.target.value);setRaw('');}}/></label><label>当前版本 <input type="number" min={0} value={version} onChange={e=>setVersion(Number(e.target.value))}/></label>
 <Button disabled={busy} onClick={()=>void run('read')}>{kind==='role_card'?'新角色卡模板':'读取版本'}</Button></Space>
 <Input.TextArea aria-label="资料 JSON" rows={10} value={raw} onChange={e=>setRaw(e.target.value)}/><Button disabled={busy||!raw} onClick={()=>void run('save')}>另存新版本</Button>
 <p><Input aria-label="审核说明" placeholder="说明已核对的内容与依据" value={note} onChange={e=>setNote(e.target.value)}/></p>
 <Button disabled={busy||!note.trim()} onClick={()=>void run('publish')}>审核并发布当前版本</Button><p role="status">{message}</p></Card>;
}
