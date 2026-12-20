import type { Ref, Span } from './research';

export type Depth = 'intro'|'review'|'advanced';
export type Summary = { ref:Ref; name:string; chapter:string; related_crime_ids:string[]; review:{status:string} };
export type Catalog = {edition:number|null; crimes:Summary[]; outline:Record<string,Record<string,string>>};
export type Evidence = {span:Span; title:string; url:string | null; kind:string; applicability:string};
export type Point = {id:string; title:string; course_note:string; levels:Record<Depth,string>; source_ids:string[]};
export type Problem = {id:string; kind:string; point_id:string; prompt:string; choices:string[]};
export type CardData = Summary & {edition:number; case_id:string; case_version:number; overview:string; elements:Record<string,string>;
  penalty:string; general:string; pitfall:string; points:Point[]; questions:Record<string,string>; exercises:Problem[]; evidence:Evidence[]};
export type Pair = {answer:string; dimensions:{title:string; sides:Record<string,string>; check:string; source_ids:string[]}[]; evidence:Evidence[]};
export type Progress = {session_id:string; edition:number; crime_id:string; point_id:string; question:string; answer:string; step:number; total:number; revealed:boolean; mode:string; dialogue:{reply:string|null;answer:string}[]};
export type Feedback = {answer:string; reference:string; feedback:string; criteria:string[]; knowledge_ids:string[]; result:string; crime_id:string};
export type Activity = {trial_id:string|null;analysis_id:string|null;report_version:number|null;id:string; activity:string; target:Ref; message:string; edition:number|null; point_id:string|null;
  answer:string|null; reference:string|null; result:string|null; created_at:string; exercise:Ref|null; feedback:string|null; criteria:string[]};

export async function studyApi<T>(_user:string,path:string,body?:unknown,key?:string):Promise<T> {
  const headers:Record<string,string> = {};
  if (body !== undefined) headers['Content-Type']='application/json';
  if (key) headers['Idempotency-Key']=key;
  const res=await fetch('/api/v1'+path,{method:body===undefined?'GET':'POST',headers,cache:'no-store',body:JSON.stringify(body)});
  if (!res.ok) {
    const error=await res.json().catch(()=>({}));
    throw new Error(error.message || '课程请求失败。');
  }
  return res.json();
}

// Reuse the same key after a lost response; a successful new attempt gets a fresh key.
export function studyCommand(user:string) {
  return async function send<T>(path:string,body:unknown):Promise<T> {
    const signature=JSON.stringify([user,path,body]);
    const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(signature));
    const slot='study-pending:'+Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,'0')).join('');
    const key=sessionStorage.getItem(slot) || crypto.randomUUID();
    sessionStorage.setItem(slot,key);
    const result=await studyApi<T>(user,path,body,key);
    sessionStorage.removeItem(slot);
    return result;
  };
}
