import {useState} from 'react';
import {Button,Space} from 'antd';
import {studyCommand} from '../api/study';
import {useIdentity} from '../identity';

export function ExportButtons({id,kind,version}:{id:string;kind:'analysis'|'trial'|'review';version?:number}){
  const {userId}=useIdentity(),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  async function save(format:string){setBusy(true);setError('');
    try{const r=await studyCommand(userId)<{download_url:string}>('/exports',{session_id:id,kind,version,format});
      const res=await fetch(r.download_url);if(!res.ok)throw new Error('下载失败');
      const url=URL.createObjectURL(await res.blob()),a=document.createElement('a');a.href=url;a.download=kind+'-'+id+'.'+format;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
    catch(e){setError(String(e));}finally{setBusy(false);}}
  return <Space wrap><Button disabled={busy} onClick={()=>void save('docx')}>导出 Word</Button><Button disabled={busy} onClick={()=>void save('json')}>导出 JSON</Button>{error}</Space>;
}
