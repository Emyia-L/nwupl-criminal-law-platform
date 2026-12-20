import {useState} from 'react';
import {Button,Input,Modal} from 'antd';
import {classroomApi} from '../api/classroom';

export default function RecoverySettings(){
 const [open,show]=useState(false),[account,setAccount]=useState(''),[password,setPassword]=useState('');
 const [code,setCode]=useState(''),[err,setError]=useState(''),[busy,wait]=useState(false);
 function close(){show(false);setPassword('');setCode('');setError('');}
 return <><Button type="text" onClick={()=>show(true)}>账号安全</Button><Modal title="账号恢复码" open={open} onCancel={close} footer={null}>
 {code?<><p>保存此码，以便在忘记密码时恢复账号。</p><code className="recovery-value">{code}</code></>:<form onSubmit={async e=>{
   e.preventDefault();wait(true);setError('');try{
    const r=await classroomApi<{recovery_code:string}>('/account/recovery-code',{username:account.trim(),password});setPassword('');setCode(r.recovery_code);
   }catch(ex){setError(String(ex));}finally{wait(false);}
 }}><p>验证当前账号和密码后生成新恢复码，先前的恢复码将失效。</p>
 <Input aria-label="当前账号" placeholder="手机号、邮箱或原用户名" autoComplete="username" required value={account} onChange={e=>setAccount(e.target.value)}/>
 <Input.Password aria-label="当前密码" placeholder="当前密码" autoComplete="current-password" required value={password} onChange={e=>setPassword(e.target.value)}/>
 {err&&<p role="alert">{err}</p>}<Button htmlType="submit" loading={busy}>生成新恢复码</Button></form>}</Modal></>;
}
