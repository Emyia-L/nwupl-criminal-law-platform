import { useEffect, useRef, useState } from 'react';
import { Alert, Button, Card, Empty, Input, Select, Space, Spin, Tag } from 'antd';
import { Link, useSearchParams } from 'react-router-dom';
import { query } from '../api/research';
import { addStagedMaterial, getStagedMaterials } from '../api/classroom';
import { useIdentity } from '../identity';
import './external.css';

type PlatformLink = { platform: string; label: string; url: string };
type LegalItem = {
  title: string;
  primary_platform: string;
  platform_label: string;
  search_keyword: string;
  direct_url: string;
  tags: string[];
  summary: string;
  published_hint: string;
  platform_links: PlatformLink[];
};
type LegalFetchResult = {
  keyword: string;
  focus: string;
  live_web_hits: number;
  items: LegalItem[];
};

const PLATFORM_CHIPS = [
  { code: 'flk', label: '国家法律法规数据库', url: 'https://flk.npc.gov.cn/' },
  { code: 'pkulaw', label: '北大法宝（案例法规优先）', url: 'https://www.pkulaw.com/' },
  { code: 'cnki', label: '中国知网（文献优先）', url: 'https://www.cnki.net/' },
  { code: 'wenshu', label: '中国裁判文书网', url: 'https://wenshu.court.gov.cn/' },
];

export default function ExternalLegalFetch() {
  const { userId, identity } = useIdentity();
  const isTeacher = identity?.role === 'teacher';
  const [params] = useSearchParams();
  const initialCrime = params.get('crime') || params.get('q') || '';
  const [keyword, setKeyword] = useState(initialCrime);
  const [focus, setFocus] = useState<'all' | 'statute' | 'paper' | 'norm'>('all');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<LegalFetchResult | null>(null);
  const [trayCount, setTrayCount] = useState(() => getStagedMaterials().length);
  const [addedIds, setAddedIds] = useState<Record<string, boolean>>({});
  const autoTriggered = useRef('');

  async function runFetch(kw = keyword, mode = focus) {
    setBusy(true);
    setError('');
    try {
      const data = await query<LegalFetchResult>(userId, '/external/legal-fetch', {
        keyword: kw.trim(),
        focus: mode,
        limit: 6,
      });
      setResult(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : '抓取失败，请稍后重试。');
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    const incoming = params.get('crime') || params.get('q') || '';
    if (incoming && incoming !== autoTriggered.current) {
      autoTriggered.current = incoming;
      setKeyword(incoming);
      void runFetch(incoming, 'all');
    }
  }, [params]);

  function stageForClassroom(item: LegalItem, idx: number) {
    const id = `legal_${idx}_${item.title.slice(0, 24)}`;
    const next = addStagedMaterial({
      id,
      kind: 'legal_source',
      title: item.title,
      subtitle: `${item.platform_label} · 检索词：${item.search_keyword}`,
      external_url: item.direct_url,
      target_route: `/sources?q=${encodeURIComponent(item.search_keyword)}`,
      summary: item.summary,
    });
    setTrayCount(next.length);
    setAddedIds((prev) => ({ ...prev, [id]: true }));
  }

  return (
    <Card
      className="ext-card"
      title="权威法律平台 AI 自动抓取与特征标注"
      extra={
        <Space wrap size={8}>
          {isTeacher && trayCount > 0 && (
            <Link to="/classes?tab=packs">
              <Button size="small" type="primary">
                课堂教学包素材篮（{trayCount}）→
              </Button>
            </Link>
          )}
          <Tag>实时联网检索 · 丹砂签章标注</Tag>
        </Space>
      }
    >
      <div className="ext-platform-bar">
        {PLATFORM_CHIPS.map((p) => (
          <a key={p.code} href={p.url} target="_blank" rel="noreferrer" className="ext-platform-pill">
            {p.label} ↗
          </a>
        ))}
      </div>

      <div className="ext-controls">
        <Input
          aria-label="权威平台抓取检索词"
          placeholder="输入具体罪名、法条或专题（如 盗窃罪、刑法修正案十二、刑事诉讼法 2012 六机关）"
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
          onPressEnter={() => void runFetch()}
          style={{ flex: 1, minWidth: 240 }}
        />
        <Select
          aria-label="抓取类型"
          value={focus}
          onChange={(v) => setFocus(v)}
          style={{ width: 210 }}
          options={[
            { value: 'all', label: '综合（法规 + 论文 + 规范）' },
            { value: 'statute', label: '最新法律修正与司法解释' },
            { value: 'paper', label: '中国知网专题学术论文' },
            { value: 'norm', label: '配套规范性文件与纪要' },
          ]}
        />
        <Button type="primary" loading={busy} onClick={() => void runFetch()}>
          AI 自动抓取与标注
        </Button>
      </div>

      {error && <Alert type="error" message={error} showIcon style={{ marginTop: 12 }} />}

      {busy && (
        <div className="ext-loading">
          <Spin />
          <span>正在联网检索权威法律平台并由大模型生成特征签章与阅读指引…</span>
        </div>
      )}

      {result && !busy && (
        <div className="ext-results">
          <div className="ext-results-meta">
            <span>
              围绕「<strong>{result.keyword}</strong>」整理出 <strong>{result.items.length}</strong> 条权威材料
              {result.live_web_hits > 0 && `（已结合 ${result.live_web_hits} 条实时联网资讯）`}
            </span>
          </div>
          {result.items.length === 0 ? (
            <Empty description="暂未抓取到匹配条目，请换个关键词重试" />
          ) : (
            <div className="ext-item-list">
              {result.items.map((item, idx) => {
                const stageId = `legal_${idx}_${item.title.slice(0, 24)}`;
                const isAdded = !!addedIds[stageId];
                return (
                  <article key={item.title + idx} className="ext-item-card">
                    <div className="ext-item-head">
                      <h4 className="ext-item-title">{item.title}</h4>
                      <div className="ext-tags">
                        {item.published_hint && <Tag>{item.published_hint}</Tag>}
                        {item.tags.map((t) => (
                          <Tag key={t}>{t}</Tag>
                        ))}
                      </div>
                    </div>
                    <div className="ext-source-line">
                      <span>
                        来源：{item.platform_label}（检索词：{item.search_keyword}） ·{' '}
                      </span>
                      <a href={item.direct_url} target="_blank" rel="noreferrer" className="ext-primary-link">
                        前往权威平台检索 ↗
                      </a>
                    </div>
                    {item.summary && <p className="ext-summary">{item.summary}</p>}
                    <div className="ext-quick-links">
                      <Space wrap size={8}>
                        <span className="ext-quick-label">直达原站：</span>
                        {item.platform_links.map((lk) => (
                          <a key={lk.platform} href={lk.url} target="_blank" rel="noreferrer" className="ext-mini-link">
                            {lk.label} ↗
                          </a>
                        ))}
                        {isTeacher && (
                          <Button
                            size="small"
                            type={isAdded ? 'default' : 'primary'}
                            ghost={!isAdded}
                            onClick={() => stageForClassroom(item, idx)}
                          >
                            {isAdded ? '✓ 已收入课堂素材篮' : '+ 收入教学任务包 / AI课件素材'}
                          </Button>
                        )}
                      </Space>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
