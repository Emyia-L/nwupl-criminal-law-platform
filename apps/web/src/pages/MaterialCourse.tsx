import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Alert, Button, Card, Empty, Input, Space, Tabs, Tag } from 'antd';
import { Link, useSearchParams } from 'react-router-dom';
import { query } from '../api/research';
import { useIdentity } from '../identity';
import PassageLinks from './PassageLinks';

type CrimeMeta = {
  id: string;
  name: string;
  full_title: string;
  article_label: string;
  has_lecture: boolean;
  has_slides: boolean;
  has_textbook: boolean;
  has_statutes: boolean;
  case_count?: number;
};

type CrimeGroup = {
  id: string;
  title: string;
  crimes: CrimeMeta[];
};

type Chapter = {
  id: string;
  number: number;
  title: string;
  crime_count: number;
  ppt_section_count: number;
  case_count?: number;
  crime_groups: CrimeGroup[];
};

type CourseSummary = {
  chapters: number;
  crimes: number;
  ppt_sections: number;
  textbook_sections: number;
  statute_articles: number;
  total_blocks: number;
};

type CourseIndex = {
  title: string;
  version: number;
  summary: CourseSummary;
  chapters: Chapter[];
};

type Bubble = {
  title: string;
  paragraphs: string[];
  urls: string[];
};

type RelatedCase = {
  id: string;
  title: string;
  chapter_id: string;
  chapter_number: number;
};

type CrimeLesson = {
  crime: {
    id: string;
    name: string;
    full_title: string;
    article_label: string;
    chapter_id: string;
    chapter_number: number;
    chapter_title: string;
    group_title: string;
    related_cases: RelatedCase[];
  };
  overview_text: string;
  lecture: { bubbles: Bubble[] } | null;
  slides: { bubbles: Bubble[] } | null;
  textbook: { bubbles: Bubble[] } | null;
  statutes: { article: string; title: string; bubbles: Bubble[] }[];
};

type ChapterFullLesson = {
  title: string;
  chapter_number?: number;
  chapter_title?: string;
  bubbles: Bubble[];
};

export function BubbleList({ bubbles }: { bubbles: Bubble[] }) {
  if (!bubbles.length) return <Empty description="暂无内容" />;
  return (
    <div className="mc-bubble-stack">
      {bubbles.map((b, i) => (
        <article key={b.title + '.' + i} className="mc-bubble-card">
          {b.title && <h4 className="mc-bubble-title">{b.title}</h4>}
          <div className="mc-bubble-body">
            {b.paragraphs.map((p, idx) => (
              <p key={idx} className="mc-bubble-para">{p}</p>
            ))}
          </div>
          {b.urls && b.urls.length > 0 && (
            <div className="mc-bubble-links">
              <PassageLinks urls={b.urls} />
            </div>
          )}
        </article>
      ))}
    </div>
  );
}

export default function MaterialCourse() {
  const { userId } = useIdentity();
  const [params, setParams] = useSearchParams();
  const [index, setIndex] = useState<CourseIndex>();
  const [crimeLesson, setCrimeLesson] = useState<CrimeLesson>();
  const [chapterLesson, setChapterLesson] = useState<ChapterFullLesson>();
  const [term, setTerm] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [activeTab, setActiveTab] = useState('lecture');
  const readerRef = useRef<HTMLDivElement>(null);

  const chapterId = params.get('chapter') || index?.chapters[0]?.id || '';
  const crimeId = params.get('crime');
  const fullMode = params.get('full') === '1';

  useEffect(() => {
    let active = true;
    query<CourseIndex>(userId, '/material-course')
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
    setCrimeLesson(undefined);
    setChapterLesson(undefined);
    setError('');
    if (!chapterId) return;

    if (crimeId) {
      setBusy(true);
      query<CrimeLesson>(userId, `/material-course/${encodeURIComponent(chapterId)}/crimes/${encodeURIComponent(crimeId)}`)
        .then((x) => {
          if (!active) return;
          setCrimeLesson(x);
          setActiveTab(x.lecture ? 'lecture' : x.slides ? 'slides' : x.textbook ? 'textbook' : 'statutes');
          setTimeout(() => readerRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60);
        })
        .catch((e) => {
          if (active) setError(e.message);
        })
        .finally(() => {
          if (active) setBusy(false);
        });
    } else if (fullMode) {
      setBusy(true);
      query<ChapterFullLesson>(userId, `/material-course/${encodeURIComponent(chapterId)}`)
        .then((x) => {
          if (!active) return;
          setChapterLesson(x);
          setTimeout(() => readerRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60);
        })
        .catch((e) => {
          if (active) setError(e.message);
        })
        .finally(() => {
          if (active) setBusy(false);
        });
    }
    return () => {
      active = false;
    };
  }, [chapterId, crimeId, fullMode, userId]);

  const activeChapter = useMemo(
    () => index?.chapters.find((c) => c.id === chapterId) || index?.chapters[0],
    [index, chapterId],
  );

  const searchResults = useMemo(() => {
    const q = term.trim();
    if (!q || !index) return null;
    const crimes: { chapter: Chapter; group: string; crime: CrimeMeta }[] = [];
    for (const ch of index.chapters) {
      for (const g of ch.crime_groups) {
        for (const c of g.crimes) {
          if (c.name.includes(q) || c.full_title.includes(q) || c.article_label.includes(q)) {
            crimes.push({ chapter: ch, group: g.title, crime: c });
          }
        }
      }
    }
    return crimes;
  }, [term, index]);

  function openChapter(id: string) {
    setParams({ chapter: id });
  }
  function openCrime(chId: string, cId: string) {
    setParams({ chapter: chId, crime: cId });
  }
  function openFullChapter(chId: string) {
    setParams({ chapter: chId, full: '1' });
  }

  const crimeTabs = useMemo(() => {
    if (!crimeLesson) return [];
    const tabs: { key: string; label: string; children: ReactNode }[] = [];
    if (crimeLesson.lecture && crimeLesson.lecture.bubbles.length > 0) {
      tabs.push({
        key: 'lecture',
        label: '专题精讲',
        children: <BubbleList bubbles={crimeLesson.lecture.bubbles} />,
      });
    }
    if (crimeLesson.slides && crimeLesson.slides.bubbles.length > 0) {
      tabs.push({
        key: 'slides',
        label: '核心要点',
        children: <BubbleList bubbles={crimeLesson.slides.bubbles} />,
      });
    }
    if (crimeLesson.textbook && crimeLesson.textbook.bubbles.length > 0) {
      tabs.push({
        key: 'textbook',
        label: '理论阐释',
        children: <BubbleList bubbles={crimeLesson.textbook.bubbles} />,
      });
    }
    if (crimeLesson.statutes.length > 0) {
      const mergedStatBubbles = crimeLesson.statutes.flatMap((st) => st.bubbles);
      tabs.push({
        key: 'statutes',
        label: `规范条文与释义（${crimeLesson.statutes.length}条）`,
        children: <BubbleList bubbles={mergedStatBubbles} />,
      });
    }
    return tabs;
  }, [crimeLesson]);

  return (
    <div className="mc-root">
      <Card title="刑法分论 · 章节与罪名学习">
        {error && <Alert type="error" message={error} showIcon style={{ marginBottom: 12 }} />}

        {index?.summary && (
          <div className="mc-summary-bar">
            <Tag color="geekblue">共 {index.summary.chapters} 章（第1—11章）</Tag>
            <Tag color="green">已编撰 {index.summary.crimes} 个罪名专题</Tag>
            <Tag color="cyan">{index.summary.ppt_sections} 节核心要点与理论对照</Tag>
            <Tag color="purple">{index.summary.statute_articles} 条分则规范汇编</Tag>
          </div>
        )}

        <Input.Search
          aria-label="筛选罪名专题"
          placeholder="搜索全书 364 个罪名或刑法条文号（如 102、264、抢劫、受贿）…"
          allowClear
          value={term}
          onChange={(e) => setTerm(e.target.value)}
          style={{ marginBottom: 14 }}
        />

        {searchResults ? (
          <div className="mc-search-results">
            <h4>检索结果：共匹配 {searchResults.length} 个罪名</h4>
            {searchResults.length === 0 ? (
              <Empty description="未找到匹配的罪名" />
            ) : (
              <div className="mc-crime-grid">
                {searchResults.slice(0, 80).map(({ chapter, crime }) => (
                  <button
                    key={crime.id}
                    type="button"
                    className={'mc-crime-card' + (crimeId === crime.id ? ' active' : '')}
                    onClick={() => openCrime(chapter.id, crime.id)}
                  >
                    <div className="mc-crime-title">{crime.name}</div>
                    <div className="mc-crime-sub">
                      第{chapter.number}章 {chapter.title}
                      {crime.article_label ? ` · ${crime.article_label}` : ''}
                    </div>
                    <div className="mc-badges">
                      {crime.has_lecture && <Tag color="blue">精讲</Tag>}
                      {crime.has_slides && <Tag color="cyan">要点</Tag>}
                      {crime.has_textbook && <Tag color="green">理论</Tag>}
                      {crime.has_statutes && <Tag color="purple">法条</Tag>}
                      {(crime.case_count ?? 0) > 0 && <Tag color="gold">{crime.case_count}案例</Tag>}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>
        ) : (
          <>
            <div className="mc-chapter-nav" role="navigation" aria-label="刑法分论章节目录">
              {index?.chapters.map((ch) => (
                <button
                  key={ch.id}
                  type="button"
                  className={'mc-chapter-pill' + (activeChapter?.id === ch.id ? ' active' : '')}
                  onClick={() => openChapter(ch.id)}
                >
                  <span className="mc-ch-num">第{ch.number}章</span>
                  <span className="mc-ch-title">{ch.title}</span>
                  <span className="mc-ch-count">
                    {ch.crime_count > 0 ? `${ch.crime_count}罪` : '总纲'}
                  </span>
                </button>
              ))}
            </div>

            {activeChapter && (
              <div className="mc-chapter-body">
                <div className="mc-chapter-header">
                  <div>
                    <h3>
                      第{activeChapter.number}章 {activeChapter.title}
                    </h3>
                    <p className="mc-chapter-desc">
                      {activeChapter.crime_count > 0
                        ? `本章收录 ${activeChapter.crime_count} 个罪名专题，点击具体罪名即可查看完整法定原文、专题精讲、核心要点、理论阐释与规范释义。`
                        : '本章为刑法各论总纲，涵盖总论与各论关系、分则体系与条文构成、罪名认定方法。'}
                    </p>
                  </div>
                  <Space wrap>
                    {(activeChapter.case_count ?? 0) > 0 && (
                      <Link to={`/cases?chapter=${encodeURIComponent(activeChapter.id)}`}>
                        <Button>查看本章案例（{activeChapter.case_count}）</Button>
                      </Link>
                    )}
                    <Button type="primary" ghost onClick={() => openFullChapter(activeChapter.id)}>
                      阅读全章精讲
                    </Button>
                  </Space>
                </div>

                {activeChapter.crime_groups.length > 0 && (
                  <div className="mc-groups">
                    {activeChapter.crime_groups.map((grp) => (
                      <div key={grp.id} className="mc-group-block">
                        <h4 className="mc-group-title">
                          {grp.title} <small>（{grp.crimes.length}个罪名）</small>
                        </h4>
                        <div className="mc-crime-grid">
                          {grp.crimes.map((c) => (
                            <button
                              key={c.id}
                              type="button"
                              className={'mc-crime-card' + (crimeId === c.id ? ' active' : '')}
                              onClick={() => openCrime(activeChapter.id, c.id)}
                            >
                              <div className="mc-crime-title">{c.name}</div>
                              {c.article_label && <div className="mc-crime-sub">{c.article_label}</div>}
                              <div className="mc-badges">
                                {c.has_lecture && <Tag color="blue">精讲</Tag>}
                                {c.has_slides && <Tag color="cyan">要点</Tag>}
                                {c.has_textbook && <Tag color="green">理论</Tag>}
                                {c.has_statutes && <Tag color="purple">法条</Tag>}
                                {(c.case_count ?? 0) > 0 && <Tag color="gold">{c.case_count}案例</Tag>}
                              </div>
                            </button>
                          ))}
                        </div>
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
            <p role="status">正在读取课程内容…</p>
          </Card>
        )}

        {crimeLesson && !busy && (
          <Card
            title={
              <div className="mc-lesson-head">
                <span className="mc-lesson-crumb">
                  第{crimeLesson.crime.chapter_number}章 {crimeLesson.crime.chapter_title}
                </span>
                <span className="mc-lesson-sep">/</span>
                <strong>{crimeLesson.crime.full_title}</strong>
              </div>
            }
            extra={
              <Button size="small" onClick={() => openChapter(crimeLesson.crime.chapter_id)}>
                收起正文
              </Button>
            }
          >
            <div className="mc-lesson-meta">
              {crimeLesson.crime.article_label && <Tag color="purple">{crimeLesson.crime.article_label}</Tag>}
              {crimeLesson.lecture && <Tag color="blue">专题精讲</Tag>}
              {crimeLesson.slides && <Tag color="cyan">核心要点</Tag>}
              {crimeLesson.textbook && <Tag color="green">理论阐释</Tag>}
              {crimeLesson.statutes.length > 0 && <Tag color="geekblue">规范条文</Tag>}
              <Link to={`/sources?crime=${encodeURIComponent(crimeLesson.crime.name)}`}>
                <Button size="small" type="primary" ghost>权威平台抓取法规与论文 ↗</Button>
              </Link>
              <Link to={`/analysis?fetch_crime=${encodeURIComponent(crimeLesson.crime.name)}`}>
                <Button size="small">定向抓取该罪实时案例 ↗</Button>
              </Link>
            </div>

            {crimeLesson.overview_text && (
              <section className="mc-overview-box" aria-label="罪名核心原文">
                <div className="mc-overview-label">罪名原文与条文依据</div>
                <div className="mc-overview-text">{crimeLesson.overview_text}</div>
              </section>
            )}

            {crimeLesson.crime.related_cases.length > 0 && (
              <div className="mc-related-box">
                <div className="mc-related-row">
                  <strong>关联案例（点击跳转案例资料模块精读）：</strong>
                  <Space wrap>
                    {crimeLesson.crime.related_cases.map((c) => (
                      <Link
                        key={c.id}
                        to={`/cases?chapter=${encodeURIComponent(c.chapter_id)}&crime=${encodeURIComponent(crimeLesson.crime.id)}&case=${encodeURIComponent(c.id)}`}
                      >
                        <Button size="small">{c.title} ↗</Button>
                      </Link>
                    ))}
                  </Space>
                </div>
              </div>
            )}

            <Tabs
              activeKey={activeTab}
              onChange={setActiveTab}
              items={crimeTabs}
            />
          </Card>
        )}

        {chapterLesson && !busy && (
          <Card
            title={<strong>{chapterLesson.title}</strong>}
            extra={
              activeChapter && (
                <Button size="small" onClick={() => openChapter(activeChapter.id)}>
                  收起正文
                </Button>
              )
            }
          >
            <BubbleList bubbles={chapterLesson.bubbles} />
          </Card>
        )}
      </div>
    </div>
  );
}
