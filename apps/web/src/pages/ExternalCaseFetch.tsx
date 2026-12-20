import { useEffect, useRef, useState } from 'react';
import { Alert, Button, Card, Empty, Input, Space, Spin, Tag } from 'antd';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { query } from '../api/research';
import { addStagedMaterial, getStagedMaterials } from '../api/classroom';
import { useIdentity } from '../identity';
import './external.css';

type PlatformLink = { platform: string; label: string; url: string };
type LiveCaseItem = {
  title: string;
  crime_tags: string[];
  feature_tags: string[];
  platform_label: string;
  search_keyword: string;
  published_date: string;
  facts: string;
  trial_process: string;
  direct_url: string;
  platform_links: PlatformLink[];
  analysis_ready_text: string;
};
type CaseFetchResult = {
  keyword: string;
  mode: string;
  live_web_hits: number;
  items: LiveCaseItem[];
};

export default function ExternalCaseFetch() {
  const { userId, identity } = useIdentity();
  const isTeacher = identity?.role === 'teacher';
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const initialCrime = params.get('fetch_crime') || '';
  const [keyword, setKeyword] = useState(initialCrime);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<CaseFetchResult | null>(null);
  const [trayCount, setTrayCount] = useState(() => getStagedMaterials().length);
  const [addedIds, setAddedIds] = useState<Record<string, boolean>>({});
  const autoTriggered = useRef('');

  async function runFetch(mode: 'auto' | 'targeted', kw = keyword) {
    setBusy(true);
    setError('');
    try {
      const data = await query<CaseFetchResult>(userId, '/external/case-fetch', {
        keyword: mode === 'auto' ? '' : kw.trim(),
        mode,
        limit: 5,
      });
      setResult(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : '实时案例抓取失败，请稍后重试。');
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    const incoming = params.get('fetch_crime') || '';
    if (incoming && incoming !== autoTriggered.current) {
      autoTriggered.current = incoming;
      setKeyword(incoming);
      void runFetch('targeted', incoming);
    }
  }, [params]);

  function stageCaseItem(item: LiveCaseItem, idx: number, asMootCourt: boolean) {
    const id = `${asMootCourt ? 'moot' : 'livecase'}_${idx}_${item.title.slice(0, 22)}`;
    const next = addStagedMaterial({
      id,
      kind: asMootCourt ? 'moot_court' : 'legal_source',
      title: asMootCourt ? `完成模拟法庭：${item.title}` : `研读近期案件：${item.title}`,
      subtitle: `${item.platform_label} · ${(item.crime_tags || []).join(' / ')}`,
      external_url: item.direct_url,
      target_route: asMootCourt ? '/courtroom?source=live' : `/analysis?fetch_crime=${encodeURIComponent(item.search_keyword)}`,
      summary: item.analysis_ready_text || `${item.facts}\n${item.trial_process}`,
    });
    setTrayCount(next.length);
    setAddedIds((prev) => ({ ...prev, [id]: true }));
  }

  return (
    <Card
      className="ext-card"
      title="全网实时案例 AI 自动抓取与案情标注"
      extra={
        <Space wrap size={8}>
          {isTeacher && trayCount > 0 && (
            <Link to="/classes?tab=packs">
              <Button size="small" type="primary">
                课堂教学包素材篮（{trayCount}）→
              </Button>
            </Link>
          )}
          <Tag>中国裁判文书网 · 北大法宝 · 实时新发案例</Tag>
        </Space>
      }
    >
      <p className="ext-hint">
        支持一键自动抓取近期新发实务案例，或输入具体罪名进行定向抓取，自动提炼案情简介、审判过程与涉罪签章。
      </p>

      <div className="ext-controls">
        <Input
          aria-label="定向抓取案情罪名或关键词"
          placeholder="输入罪名或案例关键词进行定向抓取（如 盗窃罪、受贿罪、正当防卫、高空抛物）"
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
          onPressEnter={() => void runFetch(keyword.trim() ? 'targeted' : 'auto')}
          style={{ flex: 1, minWidth: 240 }}
        />
        <Button type="primary" loading={busy} disabled={!keyword.trim()} onClick={() => void runFetch('targeted')}>
          定向抓取案情
        </Button>
        <Button loading={busy} onClick={() => void runFetch('auto', '')}>
          一键抓取最新实时案例
        </Button>
      </div>

      {error && <Alert type="error" message={error} showIcon style={{ marginTop: 12 }} />}

      {busy && (
        <div className="ext-loading">
          <Spin />
          <span>正在搜集实时新发案例并由大模型提炼案情经过、审判过程与罪名签章…</span>
        </div>
      )}

      {result && !busy && (
        <div className="ext-results">
          <div className="ext-results-meta">
            <span>
              {result.keyword ? `定向围绕「${result.keyword}」` : '自动搜集平台重点罪名'} 抓取并标注{' '}
              <strong>{result.items.length}</strong> 篇实务案情
              {result.live_web_hits > 0 && `（已实时检索 ${result.live_web_hits} 条网络动态）`}
            </span>
          </div>
          {result.items.length === 0 ? (
            <Empty description="暂未抓取到匹配案例，请重试" />
          ) : (
            <div className="ext-item-list">
              {result.items.map((item, idx) => {
                const readId = `livecase_${idx}_${item.title.slice(0, 22)}`;
                const mootId = `moot_${idx}_${item.title.slice(0, 22)}`;
                return (
                  <article key={item.title + idx} className="ext-item-card">
                    <div className="ext-item-head">
                      <h4 className="ext-item-title">{item.title}</h4>
                      <div className="ext-tags">
                        {item.published_date && <Tag>{item.published_date}</Tag>}
                        {item.crime_tags.map((t) => (
                          <Tag key={t}>{t}</Tag>
                        ))}
                        {item.feature_tags.map((t) => (
                          <Tag key={t}>{t}</Tag>
                        ))}
                      </div>
                    </div>

                    <div className="ext-source-line">
                      <span>
                        来源：{item.platform_label}（检索词：{item.search_keyword}） ·{' '}
                      </span>
                      <a href={item.direct_url} target="_blank" rel="noreferrer" className="ext-primary-link">
                        前往原网站查看 ↗
                      </a>
                    </div>

                    <div className="ext-case-body">
                      <p><strong>案情简介：</strong>{item.facts}</p>
                      <p><strong>审判过程与裁判要点：</strong>{item.trial_process}</p>
                    </div>

                    <div className="ext-case-actions">
                      <Space wrap>
                        <Button
                          size="small"
                          type="primary"
                          onClick={() => {
                            try {
                              sessionStorage.setItem(
                                'nwupl_live_courtroom_case',
                                JSON.stringify({ title: item.title, text: item.analysis_ready_text }),
                              );
                            } catch {
                              // ignore storage failure
                            }
                            navigate('/courtroom?source=live');
                          }}
                        >
                          以此案例进入模拟法庭 ↗
                        </Button>
                        {isTeacher && (
                          <>
                            <Button
                              size="small"
                              onClick={() => stageCaseItem(item, idx, false)}
                            >
                              {addedIds[readId] ? '✓ 已收入阅读素材' : '+ 收入课堂教学包（案件阅览）'}
                            </Button>
                            <Button
                              size="small"
                              onClick={() => stageCaseItem(item, idx, true)}
                            >
                              {addedIds[mootId] ? '✓ 已收入庭审任务' : '+ 收入课堂教学包（模拟法庭）'}
                            </Button>
                          </>
                        )}
                        {item.platform_links.map((lk) => (
                          <a key={lk.platform} href={lk.url} target="_blank" rel="noreferrer" className="ext-mini-link">
                            {lk.label} ↗
                          </a>
                        ))}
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
