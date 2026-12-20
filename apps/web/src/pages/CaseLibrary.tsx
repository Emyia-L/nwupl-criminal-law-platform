import { useEffect, useMemo, useRef, useState } from 'react';
import { Alert, Button, Card, Empty, Input, Space, Tag } from 'antd';
import { Link, useSearchParams } from 'react-router-dom';
import { query } from '../api/research';
import { useIdentity } from '../identity';
import { BubbleList } from './MaterialCourse';
import './study.css';

type LinkedCrime = {
  chapter_id: string;
  chapter_number: number;
  chapter_title: string;
  crime_id: string;
  name: string;
  article_label: string;
};

type CaseMeta = {
  id: string;
  title: string;
  chapter_id: string;
  chapter_number: number;
  chapter_title: string;
  linked_crimes: LinkedCrime[];
};

type CrimeFilter = {
  id: string;
  name: string;
  article_label: string;
  case_ids: string[];
};

type CaseChapter = {
  id: string;
  number: number;
  title: string;
  case_count: number;
  crimes: CrimeFilter[];
  cases: CaseMeta[];
};

type CaseIndex = {
  total_cases: number;
  chapters: CaseChapter[];
};

type Bubble = {
  title: string;
  paragraphs: string[];
  urls: string[];
};

type CaseDetail = {
  id: string;
  title: string;
  chapter_id: string;
  chapter_number: number;
  chapter_title: string;
  linked_crimes: LinkedCrime[];
  bubbles: Bubble[];
};

export default function CaseLibrary() {
  const { userId } = useIdentity();
  const [params, setParams] = useSearchParams();
  const [index, setIndex] = useState<CaseIndex>();
  const [detail, setDetail] = useState<CaseDetail>();
  const [term, setTerm] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const readerRef = useRef<HTMLDivElement>(null);

  const chapterId = params.get('chapter') || index?.chapters.find((c) => c.case_count > 0)?.id || '';
  const crimeId = params.get('crime') || '';
  const caseId = params.get('case') || '';

  useEffect(() => {
    let active = true;
    query<CaseIndex>(userId, '/material-course/cases')
      .then((x) => {
        if (active) setIndex(x);
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [userId]);

  useEffect(() => {
    let active = true;
    setDetail(undefined);
    setError('');
    if (!caseId) return;
    setBusy(true);
    query<CaseDetail>(userId, `/material-course/cases/${encodeURIComponent(caseId)}`)
      .then((x) => {
        if (!active) return;
        setDetail(x);
        setTimeout(() => readerRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60);
      })
      .catch((e) => {
        if (active) setError(e.message);
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [caseId, userId]);

  const activeChapter = useMemo(
    () => index?.chapters.find((c) => c.id === chapterId) || index?.chapters[0],
    [index, chapterId],
  );

  const visibleCases = useMemo(() => {
    if (!activeChapter) return [];
    if (!crimeId) return activeChapter.cases;
    const targetCrime = activeChapter.crimes.find((cr) => cr.id === crimeId);
    if (!targetCrime) return activeChapter.cases;
    const setIds = new Set(targetCrime.case_ids);
    return activeChapter.cases.filter((cs) => setIds.has(cs.id));
  }, [activeChapter, crimeId]);

  const searchResults = useMemo(() => {
    const q = term.trim();
    if (!q || !index) return null;
    const hits: CaseMeta[] = [];
    for (const ch of index.chapters) {
      for (const cs of ch.cases) {
        if (
          cs.title.includes(q) ||
          ch.title.includes(q) ||
          cs.linked_crimes.some((lc) => lc.name.includes(q) || lc.article_label.includes(q))
        ) {
          hits.push(cs);
        }
      }
    }
    return hits;
  }, [term, index]);

  function selectChapter(id: string) {
    setParams({ chapter: id });
  }
  function selectCrime(chId: string, crId: string) {
    if (!crId) setParams({ chapter: chId });
    else setParams({ chapter: chId, crime: crId });
  }
  function selectCase(chId: string, csId: string, crId?: string) {
    const next: Record<string, string> = { chapter: chId, case: csId };
    if (crId) next.crime = crId;
    setParams(next);
  }

  return (
    <div className="mc-root">
      <Card title="刑法分论 · 权威案例库（大罪 → 个罪 → 案例）">
        {error && <Alert type="error" message={error} showIcon style={{ marginBottom: 12 }} />}

        {index && (
          <div className="mc-summary-bar">
            <Tag color="geekblue">覆盖 11 大类章节（第1—11章）</Tag>
            <Tag color="gold">共收录 {index.total_cases} 篇权威案例精读</Tag>
            <Tag color="green">支持与罪名学习模块双向直达</Tag>
          </div>
        )}

        <Input.Search
          aria-label="筛选权威案例"
          placeholder="搜索案例名称、涉及罪名或章节（如 盗窃、受贿、指导案例）…"
          allowClear
          value={term}
          onChange={(e) => setTerm(e.target.value)}
          style={{ marginBottom: 14 }}
        />

        {searchResults ? (
          <div>
            <h4>检索结果：匹配 {searchResults.length} 篇案例</h4>
            {searchResults.length === 0 ? (
              <Empty description="未找到匹配的案例" />
            ) : (
              <div className="mc-case-list">
                {searchResults.map((cs) => (
                  <div key={cs.id} className={'mc-case-row' + (caseId === cs.id ? ' active' : '')}>
                    <button
                      type="button"
                      className="mc-case-row-main"
                      onClick={() => selectCase(cs.chapter_id, cs.id)}
                    >
                      <span className="mc-topic-idx">第{cs.chapter_number}章</span>
                      <span className="mc-case-row-title">{cs.title}</span>
                    </button>
                    {cs.linked_crimes.length > 0 && (
                      <div className="mc-case-crimes">
                        {cs.linked_crimes.slice(0, 4).map((lc) => (
                          <Link
                            key={lc.crime_id}
                            to={`/learn?chapter=${encodeURIComponent(lc.chapter_id)}&crime=${encodeURIComponent(lc.crime_id)}`}
                          >
                            <Tag color="blue">{lc.name} ↗</Tag>
                          </Link>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : (
          <>
            <div className="mc-chapter-nav" role="navigation" aria-label="案例所属大罪章节">
              {index?.chapters.map((ch) => (
                <button
                  key={ch.id}
                  type="button"
                  className={'mc-chapter-pill' + (activeChapter?.id === ch.id ? ' active' : '')}
                  onClick={() => selectChapter(ch.id)}
                >
                  <span className="mc-ch-num">第{ch.number}章</span>
                  <span className="mc-ch-title">{ch.title}</span>
                  <span className="mc-ch-count">{ch.case_count} 篇案例</span>
                </button>
              ))}
            </div>

            {activeChapter && (
              <div className="mc-chapter-body">
                <div className="mc-chapter-header">
                  <div>
                    <h3>
                      第{activeChapter.number}章 {activeChapter.title} · 案例索引
                    </h3>
                    <p className="mc-chapter-desc">
                      可先按个罪筛选对应案例，或直接点击下方案例精读；阅读时可一键跳转至罪名学习模块查看该罪的解析教学。
                    </p>
                  </div>
                  <Space wrap>
                    <Link to={`/analysis?fetch_crime=${encodeURIComponent(
                      (crimeId && activeChapter.crimes.find((c) => c.id === crimeId)?.name) || activeChapter.title
                    )}`}>
                      <Button>定向抓取实时新发案例 ↗</Button>
                    </Link>
                    <Link to={`/learn?chapter=${encodeURIComponent(activeChapter.id)}`}>
                      <Button type="primary" ghost>前往本章罪名学习 ↗</Button>
                    </Link>
                  </Space>
                </div>

                {activeChapter.crimes.length > 0 && (
                  <div className="mc-crime-filter-bar">
                    <span className="mc-filter-label">按个罪筛选：</span>
                    <Space wrap>
                      <Button
                        size="small"
                        type={!crimeId ? 'primary' : 'default'}
                        onClick={() => selectCrime(activeChapter.id, '')}
                      >
                        全部案例（{activeChapter.case_count}）
                      </Button>
                      {activeChapter.crimes.map((cr) => (
                        <Button
                          key={cr.id}
                          size="small"
                          type={crimeId === cr.id ? 'primary' : 'default'}
                          onClick={() => selectCrime(activeChapter.id, cr.id)}
                        >
                          {cr.name}（{cr.case_ids.length}）
                        </Button>
                      ))}
                    </Space>
                  </div>
                )}

                {visibleCases.length === 0 ? (
                  <Empty description="当前筛选下暂无案例" />
                ) : (
                  <div className="mc-case-list">
                    {visibleCases.map((cs, idx) => (
                      <div key={cs.id} className={'mc-case-row' + (caseId === cs.id ? ' active' : '')}>
                        <button
                          type="button"
                          className="mc-case-row-main"
                          onClick={() => selectCase(activeChapter.id, cs.id, crimeId || undefined)}
                        >
                          <span className="mc-topic-idx">{String(idx + 1).padStart(2, '0')}</span>
                          <span className="mc-case-row-title">{cs.title}</span>
                        </button>
                        {cs.linked_crimes.length > 0 && (
                          <div className="mc-case-crimes">
                            {cs.linked_crimes.slice(0, 5).map((lc) => (
                              <Link
                                key={lc.crime_id}
                                to={`/learn?chapter=${encodeURIComponent(lc.chapter_id)}&crime=${encodeURIComponent(lc.crime_id)}`}
                              >
                                <Tag color="blue">{lc.name} ↗</Tag>
                              </Link>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </>
        )}
      </Card>

      <div ref={readerRef}>
        {busy && (
          <Card>
            <p role="status">正在读取案例详情…</p>
          </Card>
        )}

        {detail && !busy && (
          <Card
            title={
              <div className="mc-lesson-head">
                <span className="mc-lesson-crumb">
                  第{detail.chapter_number}章 {detail.chapter_title}
                </span>
                <span className="mc-lesson-sep">/</span>
                <strong>{detail.title}</strong>
              </div>
            }
            extra={
              <Space wrap>
                <Link to={`/courtroom?source=case&case_id=${encodeURIComponent(detail.id)}`}>
                  <Button size="small" type="primary">以此案例进入模拟法庭 ↗</Button>
                </Link>
                <Button size="small" onClick={() => selectChapter(detail.chapter_id)}>
                  收起案例
                </Button>
              </Space>
            }
          >
            {detail.linked_crimes.length > 0 && (
              <div className="mc-related-box">
                <div className="mc-related-row">
                  <strong>关联个罪（点击跳转罪名学习解析教学）：</strong>
                  <Space wrap>
                    {detail.linked_crimes.map((lc) => (
                      <Link
                        key={lc.crime_id}
                        to={`/learn?chapter=${encodeURIComponent(lc.chapter_id)}&crime=${encodeURIComponent(lc.crime_id)}`}
                      >
                        <Button size="small" type="primary" ghost>
                          {lc.name}
                          {lc.article_label ? `（${lc.article_label}）` : ''} ↗
                        </Button>
                      </Link>
                    ))}
                  </Space>
                </div>
              </div>
            )}

            <BubbleList bubbles={detail.bubbles} />
          </Card>
        )}
      </div>
    </div>
  );
}
