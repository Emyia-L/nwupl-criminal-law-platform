import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Alert, Button, Card, Input, Space, Tag } from 'antd';
import { ApiError, getSession, readEvents, sendCommand, type SessionView } from '../api/interaction';
import { useIdentity } from '../identity';

const labels: Record<SessionView['status'], string> = {
  created: '已创建', running: '运行中', waiting_input: '等待输入', paused: '已暂停',
  completed: '已完成', cancelled: '已取消', failed: '失败',
};
const terminal = new Set(['completed', 'cancelled', 'failed']);

export default function SessionCheck() {
  const [params, setParams] = useSearchParams();
  const id = params.get('session') || '';
  const { userId: user } = useIdentity();
  const [snapshot, setSnapshot] = useState<SessionView | null>(null);
  const [answer, setAnswer] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [connected, setConnected] = useState('尚未连接');
  const [listen, setListen] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const question = snapshot?.pending_questions[0];
  const canReconnect = !listen || connected === '连接失败';

  useEffect(() => { setAnswer(''); }, [question?.id, id]);
  useEffect(() => {
    setSnapshot(null);
    if (!id) return;
    const controller = new AbortController();
    let latest: SessionView | null = null;
    async function refresh() {
      latest = await getSession(id, user, controller.signal);
      if (!controller.signal.aborted) setSnapshot(latest);
      return latest;
    }
    async function connect() {
      let cursor = '';
      try {
        let current = await refresh();
        cursor = current.cursor;
        if (!listen) { setConnected('已断开（会话继续保留）'); return; }
        if (terminal.has(current.status)) { setConnected('会话已结束'); return; }
        let failures = 0;
        while (!controller.signal.aborted) {
          try {
            setConnected(failures ? '正在重连' : '已连接');
            await readEvents(current.events_url, user, cursor, controller.signal, async event => {
              cursor = event.cursor;
              current = await refresh();
            });
            if (latest && terminal.has(latest.status)) { setConnected('会话已结束'); return; }
          } catch (reason) {
            if (controller.signal.aborted) return;
            if (reason instanceof ApiError) {
              if (reason.code === 'EVENT_CURSOR_EXPIRED') {
                current = await refresh(); cursor = current.cursor;
              } else throw reason;
            }
          }
          if (++failures > 5) throw new Error('连接暂时中断，可点击“重新连接”恢复。');
          setConnected('正在重连');
          await new Promise(resolve => setTimeout(resolve, 1000));
        }
      } catch (reason) {
        if (!controller.signal.aborted) {
          setError(reason instanceof Error ? reason.message : '读取会话失败。');
          setConnected('连接失败');
        }
      }
    }
    void connect();
    return () => controller.abort();
  }, [id, user, listen, attempt]);

  async function create() {
    setBusy(true); setError('');
    try {
      const accepted = await sendCommand('', { label: '会话通信验证' }, user);
      setListen(true); setParams({ session: accepted.session_id });
    } catch (reason) { setError(reason instanceof Error ? reason.message : '创建失败。'); }
    finally { setBusy(false); }
  }

  async function command(operation: 'input' | 'pause' | 'continue' | 'cancel', cannotAnswer = false) {
    if (!snapshot) return;
    setBusy(true); setError('');
    try {
      const body = operation === 'input' ? { expected_revision: snapshot.revision,
        answers: cannotAnswer ? {} : { [question!.id]: answer.trim() },
        cannot_answer: cannotAnswer ? [question!.id] : [] } : { expected_revision: snapshot.revision, operation };
      await sendCommand(`/${id}/${operation === 'input' ? 'inputs' : 'control'}`, body, user);
      setSnapshot(await getSession(id, user));
      setAnswer('');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '提交失败。');
      const current = await getSession(id, user).catch(() => null);
      if (current) setSnapshot(current);
    } finally { setBusy(false); }
  }

  return <section className="session-check">
    <div className="eyebrow">DEVELOPMENT CHECK</div><h1>会话通信自检</h1>
    <Alert type="info" showIcon title="开发联调入口" description="验证输入保存、事件回放与断线恢复。本页不调用法律分析模型，不生成案件结论。" />
    <Space wrap className="session-controls">
      <Button type="primary" onClick={() => void create()} loading={busy}>新建自检会话</Button>
      {id && <Button onClick={() => { setError(''); setListen(canReconnect); setAttempt(value => value+1); }}>
        {canReconnect ? '重新连接' : '断开事件连接'}</Button>}
    </Space>
    {error && <Alert type="error" showIcon title={error} />}
    {snapshot && <>
      <Card title="已保存的会话" extra={<Tag data-testid="session-status">{labels[snapshot.status]}</Tag>}>
        <p className="session-id">会话编号：{snapshot.session_id}</p>
        <p>事件连接：<span data-testid="stream-status">{connected}</span></p>
        <p>刷新页面会恢复此地址的会话；断开事件连接不会取消会话。</p>
        <Space wrap>
          <Button disabled={busy || snapshot.status !== 'waiting_input'} onClick={() => void command('pause')}>暂停</Button>
          <Button disabled={busy || snapshot.status !== 'paused'} onClick={() => void command('continue')}>继续</Button>
          <Button danger disabled={busy || terminal.has(snapshot.status)} onClick={() => void command('cancel')}>取消会话</Button>
        </Space>
      </Card>
      {question && <Card title="待答问题">
        <p>{question.prompt}</p>
        <Input.TextArea aria-label="测试输入" value={answer} onChange={event => setAnswer(event.target.value)} maxLength={24000}
          disabled={busy || snapshot.status !== 'waiting_input'} autoSize={{ minRows: 3, maxRows: 8 }} />
        <Space wrap className="session-controls">
          <Button type="primary" loading={busy} disabled={!answer.trim() || snapshot.status !== 'waiting_input'} onClick={() => void command('input')}>提交输入</Button>
          <Button disabled={busy || snapshot.status !== 'waiting_input'} onClick={() => void command('input', true)}>暂时无法补充</Button>
        </Space>
      </Card>}
      <div className="session-grid">
        <Card title="服务端已保存的输入"><ol>{snapshot.submissions.map(value => <li key={value.question_id}>
          <strong>{value.question_id}</strong>：{value.cannot_answer ? '暂时无法补充' : value.answer}</li>)}</ol>
          {!snapshot.submissions.length && <p className="quiet">尚未提交输入。</p>}</Card>
        <Card title="可见事件记录"><ol data-testid="event-history">{snapshot.history.map(event => <li key={event.event_id}>{event.message}</li>)}</ol></Card>
      </div>
    </>}
  </section>;
}
