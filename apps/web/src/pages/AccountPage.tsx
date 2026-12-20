import {useState,type FormEvent} from 'react';
import {Input,Modal,Radio} from 'antd';
import {classroomApi} from '../api/classroom';
import {useIdentity} from '../identity';
import './account.css';

type Mode='login'|'register'|'reset';
type Policy='平台协议'|'隐私政策';

export default function AccountPage(){
 const {refresh,error}=useIdentity();
 const [mode,setMode]=useState<Mode>('login'),[role,setRole]=useState('student');
 const [account,setAccount]=useState(''),[password,setPassword]=useState(''),[name,setName]=useState('');
 const [invite,setInvite]=useState('');
 const [code,setCode]=useState(''),[issued,setIssued]=useState(''),[policy,setPolicy]=useState<Policy|null>(null);
 const [busy,setBusy]=useState(false),[message,setMessage]=useState('');
 function change(next:Mode){setMode(next);setPassword('');setCode('');setMessage('');}
 async function send(e:FormEvent){
   e.preventDefault();setBusy(true);setMessage('');
   const data={username:account.trim(),password};
   try{
     if(mode==='login'){
       await classroomApi('/account/login',data);await refresh();
     }else if(mode==='register'){
       if(!/^(1\d{10}|[^\s@]+@[^\s@]+\.[^\s@]+)$/.test(data.username))throw Error('请输入 11 位手机号或完整邮箱地址。');
       const result=await classroomApi<{recovery_code:string}>('/account/register',{...data,role,display_name:name,auto_login:false,invite_code:role==='teacher'?invite.trim():''});
       setIssued(result.recovery_code);
     }else{
       const result=await classroomApi<{recovery_code:string}>('/account/reset-password',{...data,recovery_code:code.trim()});
       setIssued(result.recovery_code);
     }
   }catch(e){setMessage(e instanceof Error?e.message:'操作失败，请重试。');}finally{setBusy(false);}
 }
 return <main className="auth-layout">
   <aside className="auth-art" aria-label="西北政法大学校徽与獬豸剪纸背景"><img className="auth-bg-emblem" src="/nwupl-emblem.png" alt="" /><div className="auth-school"><span/>西北政法大学 · 獬豸明法</div>
   <div className="auth-duet-badges"><img src="/nwupl-emblem.png" alt="西北政法大学校徽"/><img src="/xiezhi-papercut.jpg" alt="獬豸剪纸团花"/></div>
   <div className="auth-caption"><h2>刑法分论<br/>智能教学工作台</h2><p>罪名学习　/　典案镜鉴　/　寻章稽典　/　丹墀听讼</p></div></aside>
   <section className="auth-pane"><div className="auth-box">
   <h1>{mode==='login'?'刑法智析':mode==='register'?'注册账号':'找回密码'}</h1>
   <form onSubmit={send}>
   {mode==='register'&&<Radio.Group aria-label="注册身份" optionType="button" buttonStyle="solid" value={role} onChange={e=>setRole(e.target.value)} options={[{label:'学生注册',value:'student'},{label:'教师注册',value:'teacher'}]}/>}
   <Input aria-label="手机号或邮箱地址" placeholder="请输入手机号/邮箱地址" required value={account} maxLength={64} autoComplete="username" onChange={e=>setAccount(e.target.value)}/>
   {mode==='register'&&role==='teacher'&&<Input.Password aria-label="教师邀请码" placeholder="请输入教师邀请码" required value={invite} maxLength={128} onChange={e=>setInvite(e.target.value)}/>}
   {mode==='register'&&<Input aria-label="姓名" placeholder="请输入姓名" required value={name} maxLength={80} onChange={e=>setName(e.target.value)}/>}
   {mode==='reset'&&<><p className="auth-note">使用保存的账号恢复码设置新密码。</p><Input aria-label="恢复码" required value={code} maxLength={128} placeholder="请输入恢复码" onChange={e=>setCode(e.target.value)}/></>}
   <Input.Password aria-label="密码" placeholder={mode==='login'?'请输入密码':mode==='reset'?'请输入新密码（至少 8 位）':'请设置密码（至少 8 位）'} required minLength={8} maxLength={128} autoComplete={mode==='login'?'current-password':'new-password'} value={password} onChange={e=>setPassword(e.target.value)}/>
   {mode!=='reset'&&<p className="auth-note">注册登录即代表已阅读并同意<button type="button" onClick={()=>setPolicy('平台协议')}>平台协议</button>与<button type="button" onClick={()=>setPolicy('隐私政策')}>隐私政策</button></p>}
   <div className="auth-links">{mode==='login'?<><button type="button" onClick={()=>change('reset')}>忘记密码</button><button type="button" onClick={()=>change('register')}>立即注册</button></>:<button type="button" onClick={()=>change('login')}>返回登录</button>}</div>
   {(message||error)&&<p role="alert">{message||error}</p>}
   <button className="auth-primary" disabled={busy} type="submit">{busy?'处理中…':mode==='login'?'登录':mode==='register'?'注册账号':'重设密码'}</button>
   </form></div></section>
   <Modal open={!!policy} title={policy} footer={null} onCancel={()=>setPolicy(null)}>
   {policy==='隐私政策'?<><p>系统保存账号标识、姓名、身份以及加盐后的密码摘要。浏览器通过会话 Cookie 保持登录，退出后当前会话失效。</p><p>课堂教师可以查看班级成员、作业及批注。选择模型辅助分析时，相关教学材料会提交到系统配置的模型服务。请使用教学材料，避免上传真实当事人隐私。</p></>:<p>本平台用于刑法课程学习、课堂作业和模拟训练。请按本人身份注册，使用获准用于教学的材料，妥善保管账号和恢复码。模型反馈供学习参考，课程评价以教师审阅为准。</p>}
   </Modal>
   <Modal open={!!issued} title="请保存账号恢复码" closable={false} keyboard={false} mask={{closable:false}} footer={<button className="auth-primary" onClick={()=>{setIssued('');change('login');setMessage('请使用账号和密码登录。');}}>已保存，去登录</button>}>
   <p>忘记密码时需要使用此码。请复制到安全的位置。</p><code className="recovery-value">{issued}</code></Modal>
 </main>;
}
