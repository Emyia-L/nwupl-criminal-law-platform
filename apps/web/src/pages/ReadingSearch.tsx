import {useState} from 'react';
import {Alert, Button, Card, Input} from 'antd';
import {useIdentity} from '../identity';
import {query, type Hit} from '../api/research';
import PassageLinks from './PassageLinks';

export default function ReadingSearch({topic = ''}: {topic?: string}) {
  const {userId} = useIdentity();
  const [term, setTerm] = useState(topic);
  const [hits, setHits] = useState<Hit[]>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function find() {
    setBusy(true); setError(''); setHits(undefined);
    try {
      const result = await query<{items: Hit[]}>(userId, '/sources/search', {
        query:term.trim(), mode:'hybrid', category:'course_material', limit:5
      });
      setHits(result.items);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '检索失败，请重试。');
    } finally { setBusy(false); }
  }
  return <Card title="查阅课程原文"><form onSubmit={e=>{e.preventDefault(); if(term.trim() && !busy) void find();}}>
    <label>罪名、条文或争点<Input maxLength={500} value={term} onChange={e=>setTerm(e.target.value)}/></label>
    <Button htmlType="submit" loading={busy} disabled={!term.trim()}>查阅资料</Button>
  </form>{error && <Alert type="error" title={error}/>}
    {hits?.length === 0 && <p>没有找到匹配的课程原文。</p>}
    {hits?.map(hit=><details key={hit.span.id}><summary>{hit.source.title} · {hit.span.locator}</summary>
      <blockquote>{hit.span.text}</blockquote><PassageLinks urls={hit.span.urls}/></details>)}
  </Card>;
}
