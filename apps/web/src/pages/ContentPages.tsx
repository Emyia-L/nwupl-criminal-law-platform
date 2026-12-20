import Editorial from './Editorial';
import CaseLibrary from './CaseLibrary';
import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Alert, Button, Card, Empty, Spin, Tag } from 'antd';
import { accessJson, type ContentSummary, type PublicCase } from '../api/access';
import { useIdentity } from '../identity';

const statuses: Record<string, string> = { draft: '草稿', pending_review: '待审核', published: '已发布', archived: '已归档' };
const kinds: Record<string, string> = { crime: '罪名', knowledge_point: '知识点', source: '法源', case: '案例',
  teacher_guide: '教师参考', trial_package: '训练包', rubric: '评分量表' };

export function CasesPage() {
  const location = useLocation();
  const selectedId = location.pathname.split('/')[2];
  const version = new URLSearchParams(location.search).get('version');
  const { userId } = useIdentity();
  const [cases, setCases] = useState<PublicCase[] | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    accessJson<{ items: PublicCase[] }>('/cases', userId, controller.signal).then(value => setCases(selectedId ?
      value.items.filter(c=>c.ref.id===selectedId && (!version || String(c.ref.version)===version)) : value.items))
      .catch(reason => { if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : '读取失败。'); });
    return () => controller.abort();
  }, [userId,selectedId,version]);
  return <section className="content-page"><div className="eyebrow">TEACHING CASES</div><h1>案例资料</h1>
    <p>按刑法分论大罪与个罪浏览权威案例精读，并支持与罪名学习模块双向跳转。</p>
    {!selectedId && <CaseLibrary />}
    {error ? <Alert type="error" title={error} /> : cases === null ? <Spin /> : cases.length > 0 ?
      cases.map(value => <Card key={`${value.ref.id}:${value.ref.version}`} title={value.title} extra={<Tag>v{value.ref.version}</Tag>}>
        <Link to={`/analysis?case_id=${value.ref.id}&case_version=${value.ref.version}`}>分析此案例</Link><p>{value.background}</p>{value.materials.map(material => <section key={material.id}>
          <h3>{material.title}</h3><p>{material.text}</p></section>)}</Card>) : null}
  </section>;
}

function strings(value: unknown): string[] { return Array.isArray(value) ? value.filter(v => typeof v === 'string') : []; }
function text(value: unknown): string { return typeof value === 'string' ? value : ''; }

function ContentReader({ content }: { content: Record<string, unknown> }) {
  const headings: Record<string, string> = { background: '案例背景', chapter: '章节', consolidation_note: '版本与适用说明',
    normative_explanation: '规范说明', course_viewpoint: '课程观点', witness_limits: '证人边界', accepted_disagreement: '评价原则' };
  const lists: Record<string, string> = { objectives: '教学目标', accepted_paths: '可接受分析路径', missing_questions: '待核实问题',
    forbidden_assumptions: '禁止补造的事实', public_material_ids: '公开材料编号' };
  const blocks = ['materials', 'spans', 'criteria', 'stages'];
  return <div className="content-reader">
    {Object.entries(headings).map(([key, label]) => text(content[key]) && <section key={key}><h3>{label}</h3><p>{text(content[key])}</p></section>)}
    {Object.entries(lists).map(([key, label]) => strings(content[key]).length > 0 && <section key={key}><h3>{label}</h3>
      <ul>{strings(content[key]).map((value, i) => <li key={i}>{value}</li>)}</ul></section>)}
    {blocks.map(key => Array.isArray(content[key]) && (content[key] as Record<string, unknown>[]).map((value, i) => <section key={`${key}:${i}`}>
      <h3>{text(value.title) || text(value.locator) || text(value.stage)}</h3><p>{text(value.text) || text(value.completion)}</p>
      {typeof value.weight === 'number' && <p>权重：{value.weight}%</p>}
      {value.anchors && typeof value.anchors === 'object' ? <ul>{Object.entries(value.anchors).map(([level, note]) => <li key={level}>{level}级：{String(note)}</li>)}</ul> : null}
    </section>))}
  </div>;
}

export function TeacherPage() {
  const { userId, identity } = useIdentity();
  const [items, setItems] = useState<ContentSummary[]>([]);
  const [selected, setSelected] = useState<ContentSummary | null>(null);
  const [detail, setDetail] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    if (identity?.role !== 'teacher') return;
    const controller = new AbortController();
    accessJson<{ items: ContentSummary[] }>('/admin/content', userId, controller.signal).then(value => setItems(value.items))
      .catch(reason => { if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : '读取失败。'); });
    return () => controller.abort();
  }, [userId, identity?.role]);
  useEffect(() => {
    setDetail(null);
    if (!selected || identity?.role !== 'teacher') return;
    const controller = new AbortController();
    accessJson<{ content: Record<string, unknown> }>(`/admin/content/${encodeURIComponent(selected.ref.id)}?version=${selected.ref.version}&kind=${selected.kind}`, userId, controller.signal)
      .then(value => setDetail(value.content)).catch(reason => { if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : '读取失败。'); });
    return () => controller.abort();
  }, [selected, userId, identity?.role]);
  return <section className="content-page"><div className="eyebrow">TEACHER WORKSPACE</div><h1>教师工作区</h1>
    {!identity ? <Spin /> : identity.role !== 'teacher' ? <Alert type="warning" showIcon title="仅向授权教师开放" description="请使用教师账号登录。" /> : <>
      <Editorial/><Alert type="info" showIcon title="教师资料预览" description="可从上方编辑器另存新版本并提交审核。角色私有笔记不在教师默认预览范围。" />
      {error && <Alert type="error" title={error} />}
      <div className="teacher-content-grid"><div className="content-list">{items.map(value => <Card size="small" key={`${value.kind}:${value.ref.id}:${value.ref.version}`}>
        <Tag>{kinds[value.kind] || value.kind}</Tag><Tag>{statuses[value.status] || value.status}</Tag>
        <h3>{value.title}</h3><p>{value.ref.id} · v{value.ref.version}</p>
        <Button onClick={() => { setError(''); setSelected(value); }}>预览资料</Button>
      </Card>)}</div><Card className="teacher-reader" title={selected?.title || '选择一份资料'}>
        {selected && <p><Tag>{statuses[selected.status]}</Tag><span className="quiet">教师预览，不改变发布状态</span></p>}
        {detail ? <ContentReader content={detail} /> : selected ? <Spin /> : <Empty description="选择资料后在此预览" />}
      </Card></div>
    </>}
  </section>;
}
