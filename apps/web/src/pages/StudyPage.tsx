import MaterialCourse from './MaterialCourse';
import { useEffect, useState } from 'react';
import { Alert, Button, Card, Space } from 'antd';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { useIdentity } from '../identity';
import { studyApi, type Activity, type CardData, type Catalog, type Depth } from '../api/study';
import { ComparisonPanel, KnowledgeCard } from './StudyCard';
import { Practice, Tutor } from './StudyPractice';
import './study.css';

export function StudyPage() {
  const { userId } = useIdentity();
  const { crimeId } = useParams();
  const [params, setParams] = useSearchParams();
  const version = params.get('edition');
  const [index, setIndex] = useState<Catalog>();
  const [card, setCard] = useState<CardData>();
  const [error, setError] = useState('');
  const [depth, setDepth] = useState<Depth>('intro');
  const suffix = version ? '?edition=' + encodeURIComponent(version) : '';

  useEffect(() => {
    if (!userId) return;
    let active = true;
    setIndex(undefined);
    setCard(undefined);
    setError('');
    studyApi<Catalog>(userId, '/catalog' + suffix)
      .then(async (data) => {
        if (!active) return;
        setIndex(data);
        const id = crimeId || data.crimes[0]?.ref.id;
        if (id && data.crimes.some((c) => c.ref.id === id)) {
          const value = await studyApi<CardData>(userId, '/crimes/' + id + '?edition=' + data.edition);
          if (active) setCard(value);
        }
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [userId, suffix, crimeId]);

  const point = card?.points.find((p) => p.id === params.get('point')) || card?.points[0];
  const names = Object.fromEntries(index?.crimes.map((c) => [c.ref.id, c.name]) || []);
  function choose(p: string) {
    setParams({ edition: String(card!.edition), point: p });
  }

  return (
    <section className="study-page">
      <h1>罪名学习</h1>
      <MaterialCourse />
      {error && <Alert type="error" title={error} />}
      {index && index.crimes.length > 0 && (
        <Card title="互动练习课程">
          <Space wrap>
            {index.crimes.map((c) => (
              <Link key={c.ref.id} to={'/learn/' + c.ref.id + '?edition=' + index.edition}>
                {c.name}
              </Link>
            ))}
          </Space>
        </Card>
      )}
      {card && point && (
        <div key={card.ref.id + ':' + card.edition}>
          <KnowledgeCard
            card={card}
            point={point}
            depth={depth}
            setDepth={setDepth}
            choose={choose}
            base={'?edition=' + card.edition}
          />
          <Link to={'/analysis?case_id=' + card.case_id + '&case_version=' + card.case_version}>
            分析关联案例
          </Link>
          <ComparisonPanel card={card} depth={depth} user={userId} names={names} />
          <Tutor
            key={point.id}
            card={card}
            point={point.id}
            depth={depth}
            user={userId}
            resume={params.get('session')}
          />
          <Practice card={card} user={userId} choose={choose} />
        </div>
      )}
    </section>
  );
}

export function HistoryPage() {
  const { userId } = useIdentity();
  const [items, setItems] = useState<Activity[]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(true);
  type Page = { activities: Activity[]; next_cursor: string | null };

  useEffect(() => {
    if (!userId) return;
    let active = true;
    studyApi<Page>(userId, '/learning')
      .then((p) => {
        if (active) {
          setItems(p.activities);
          setNext(p.next_cursor);
        }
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
  }, [userId]);

  async function more() {
    setBusy(true);
    try {
      const page = await studyApi<Page>(userId, '/learning?cursor=' + next);
      setItems((old) => [...old, ...page.activities]);
      setNext(page.next_cursor);
    } catch (e) {
      setError(e instanceof Error ? e.message : '读取失败');
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="study-page">
      <h1>学习记录</h1>
      {error && <Alert type="error" title={error} />}
      {!busy && !items.length && <p>完成问答或提交练习后，可在这里回看。</p>}
      {items.some((a) => a.result === 'retry') && (
        <Card title="本次练习的复习建议">
          {items
            .filter((a) => a.result === 'retry')
            .map((a) => (
              <p key={a.id}>
                {a.message} · {a.feedback}　
                <Link to={'/learn/' + a.target.id + '?edition=' + a.edition + '&point=' + a.point_id}>
                  重看对应知识点与练习
                </Link>
              </p>
            ))}
        </Card>
      )}
      {items.map((a) => (
        <Card key={a.id} title={a.message}>
          <p>
            {a.activity === 'exercise'
              ? '随堂练习'
              : a.activity === 'study'
                ? '引导问答'
                : a.activity === 'analysis'
                  ? '案例分析'
                  : a.activity}{' '}
            · {a.exercise?.id || a.target.id} · v{a.edition || a.target.version} ·{' '}
            {new Date(a.created_at).toLocaleString('zh-CN')}
          </p>
          {a.answer && (
            <p>
              {a.activity === 'exercise' ? '我的作答' : '当前讲解'}　{a.answer}
            </p>
          )}
          {a.reference && <p>参考　{a.reference}</p>}
          {a.result && <p>{{ correct: '回答正确', retry: '需要复习', self_review: '论证自评' }[a.result]}</p>}
          {a.feedback && (
            <details>
              <summary>当次反馈</summary>
              <p>{a.feedback}</p>
              <ul>
                {a.criteria.map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
            </details>
          )}
          {a.trial_id && <Link to={'/reviews/' + a.trial_id}>返回庭审复盘</Link>}
          {a.analysis_id && (
            <Link to={'/analysis/' + a.analysis_id + '?version=' + a.report_version}>
              查看当次分析报告 v{a.report_version}
            </Link>
          )}
          {a.edition && (
            <Link
              to={
                '/learn/' +
                a.target.id +
                '?edition=' +
                a.edition +
                '&point=' +
                a.point_id +
                (a.activity === 'study' ? '&session=' + a.id : '')
              }
            >
              返回对应知识点
            </Link>
          )}
        </Card>
      ))}
      {next && (
        <Button disabled={busy} onClick={() => void more()}>
          更多记录
        </Button>
      )}
    </section>
  );
}
