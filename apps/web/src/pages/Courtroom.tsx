import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { Alert, Button, Card, Empty, Input, Progress, Select, Space, Spin, Tag } from 'antd';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { query } from '../api/research';
import { useIdentity } from '../identity';
import {
  CourtPanoramaSVG,
  ROLE_META,
  StickRolePortrait,
  type CharacterPose,
  type CourtRole,
} from './CourtVisuals';
import './courtroom-scene.css';

type CaseEnv = {
  title: string;
  charges: string[];
  facts_summary: string;
  core_issues: string[];
  key_evidence: string[];
  prosecutor_brief: string;
  defender_brief: string;
  witness_name: string;
  witness_brief: string;
};

type TurnEntry = {
  index: number;
  stage: string;
  role: CourtRole;
  is_student: boolean;
  text: string;
};

type Suggestion = {
  category: string;
  title: string;
  speech: string;
};

type Evaluation = {
  score: number;
  grade: string;
  dimensions: { name: string; score: number; comment: string }[];
  strengths: string[];
  improvements: string[];
  overall_comment: string;
};

type LiveSession = {
  id: string;
  status: 'running' | 'completed';
  student_role: 'prosecutor' | 'defender';
  source_kind: string;
  source_case_id?: string | null;
  created_at: string;
  updated_at: string;
  env: CaseEnv;
  turn_index: number;
  total_turns: number;
  current_stage: string;
  current_stage_label: string;
  next_role: CourtRole | null;
  next_is_student: boolean;
  next_goal: string;
  history: TurnEntry[];
  suggestions: Suggestion[];
  evaluation: Evaluation | null;
};

type SessionSummary = {
  id: string;
  title: string;
  charges: string[];
  student_role: 'prosecutor' | 'defender';
  status: string;
  score?: number | null;
  grade?: string | null;
  turn_count: number;
  created_at: string;
  updated_at: string;
  source_kind: string;
  source_case_id?: string | null;
};

type CaseOption = {
  id: string;
  title: string;
  chapter_number: number;
  chapter_title: string;
};

const LIVE_CASE_STORAGE_KEY = 'nwupl_live_courtroom_case';
const POSE_BY_INDEX: CharacterPose[] = ['evidence', 'law', 'rebuttal'];

function renderInlineBold(text: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((p, i) => {
    if (p.startsWith('**') && p.endsWith('**') && p.length > 4) {
      return <strong key={i} className="cr-kw-bold">{p.slice(2, -2)}</strong>;
    }
    return <span key={i}>{p}</span>;
  });
}

function FormattedCourtSpeech({ text, streaming }: { text: string; streaming: boolean }) {
  const lines = text.replace(/\r\n/g, '\n').split('\n');
  const nodes: ReactNode[] = [];
  let bullets: ReactNode[] = [];

  const flushBullets = (seed: number) => {
    if (!bullets.length) return;
    nodes.push(<ul key={`ul-${seed}`} className="cr-speech-ul">{bullets}</ul>);
    bullets = [];
  };

  lines.forEach((raw, idx) => {
    const line = raw.trim();
    if (!line) {
      flushBullets(idx);
      return;
    }
    const bm = line.match(/^[-*•·]\s+(.+)$/);
    if (bm) {
      bullets.push(<li key={`li-${idx}`}>{renderInlineBold(bm[1])}</li>);
      return;
    }
    flushBullets(idx);
    nodes.push(<p key={`p-${idx}`} className="cr-speech-p">{renderInlineBold(line)}</p>);
  });
  flushBullets(lines.length);

  return (
    <div className="cr-speech-rich">
      {nodes}
      {streaming && <span className="cr-stream-cursor" aria-hidden="true">▍</span>}
    </div>
  );
}

function useStreamingText(fullText: string, streamKey: string) {
  const [shown, setShown] = useState(0);
  useEffect(() => {
    setShown(0);
    if (!fullText) return;
    const step = fullText.length > 160 ? 3 : 2;
    const timer = setInterval(() => {
      setShown((prev) => {
        if (prev + step >= fullText.length) {
          clearInterval(timer);
          return fullText.length;
        }
        return prev + step;
      });
    }, 24);
    return () => clearInterval(timer);
  }, [fullText, streamKey]);

  const done = shown >= fullText.length;
  return {
    visibleText: done ? fullText : fullText.slice(0, shown),
    streaming: !done,
    skip: () => setShown(fullText.length),
  };
}

function EvaluationOverlay({
  evaluation,
  studentRole,
  onReplay,
  onExit,
  busy,
}: {
  evaluation: Evaluation;
  studentRole: 'prosecutor' | 'defender';
  onReplay: () => void;
  onExit: () => void;
  busy: boolean;
}) {
  return (
    <div className="cr-eval-backdrop">
      <Card className="cr-eval-card" title={`庭审宣判结案 · ${ROLE_META[studentRole].label}角色表现评价`}>
        <div className="cr-eval-top">
          <div className="cr-eval-score-box">
            <div className="cr-eval-score">{evaluation.score}</div>
            <Tag color="gold">{evaluation.grade}</Tag>
          </div>
          <p className="cr-eval-overall">{evaluation.overall_comment}</p>
        </div>

        <div className="cr-eval-dims">
          {evaluation.dimensions.map((d) => (
            <div key={d.name} className="cr-eval-dim">
              <div className="cr-eval-dim-head">
                <strong>{d.name}</strong>
                <span>{d.score} 分</span>
              </div>
              <Progress percent={d.score} showInfo={false} strokeColor="#0d9488" size="small" />
              <p className="cr-eval-dim-note">{d.comment}</p>
            </div>
          ))}
        </div>

        <div className="cr-eval-lists">
          <div className="cr-eval-list-col">
            <h4>亮点表现</h4>
            <ul>
              {evaluation.strengths.map((s, i) => (
                <li key={i}>{s}</li>
              ))}
            </ul>
          </div>
          <div className="cr-eval-list-col">
            <h4>针对本案的改进建议</h4>
            <ul>
              {evaluation.improvements.map((s, i) => (
                <li key={i}>{s}</li>
              ))}
            </ul>
          </div>
        </div>

        <div className="cr-eval-actions">
          <Space wrap>
            <Button type="primary" loading={busy} onClick={onReplay}>
              基于本案重新模拟（全新实时推演）
            </Button>
            <Button onClick={onExit}>退出模拟法庭并返回记录</Button>
          </Space>
        </div>
      </Card>
    </div>
  );
}

function LiveStage({
  session,
  onRefresh,
  onExit,
  onReplay,
}: {
  session: LiveSession;
  onRefresh: (next: LiveSession) => void;
  onExit: () => void;
  onReplay: (role: 'prosecutor' | 'defender') => void;
}) {
  const { userId } = useIdentity();
  const [introClear, setIntroClear] = useState(true);
  const [showDossier, setShowDossier] = useState(false);
  const [showTranscript, setShowTranscript] = useState(false);
  const [showEval, setShowEval] = useState(false);
  const [speech, setSpeech] = useState('');
  const [hoverPose, setHoverPose] = useState<CharacterPose>('idle');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  // Auto-collapse left sidebar & enter true fullscreen browser courtroom
  useEffect(() => {
    document.body.classList.add('cr-immersive-mode');
    return () => {
      document.body.classList.remove('cr-immersive-mode');
    };
  }, []);

  // Panoramic fade-in before first character enters
  useEffect(() => {
    setIntroClear(true);
    const timer = setTimeout(() => setIntroClear(false), 1000);
    return () => clearTimeout(timer);
  }, [session.id]);

  // Reset hover pose when turn changes
  useEffect(() => {
    setHoverPose('idle');
  }, [session.turn_index]);

  const lastTurn = session.history[session.history.length - 1];
  const isCompleted = session.status === 'completed';
  const isStudentTurn = !isCompleted && session.next_is_student && !introClear;

  // All AI roles enter from LEFT; Student role enters from RIGHT
  const activePortraitRole: CourtRole | null = introClear
    ? null
    : isStudentTurn
      ? session.student_role
      : lastTurn?.role ?? 'judge';
  const portraitSide: 'left' | 'right' = isStudentTurn
    ? 'right'
    : lastTurn?.is_student
      ? 'right'
      : 'left';

  const activePose: CharacterPose = isStudentTurn ? hoverPose : 'idle';
  const streamKey = `${session.id}:${lastTurn?.index ?? 0}`;
  const { visibleText, streaming, skip } = useStreamingText(lastTurn?.text || '', streamKey);

  async function advanceAi() {
    setBusy(true);
    setError('');
    try {
      const next = await query<LiveSession>(
        userId,
        `/live-courtroom/sessions/${encodeURIComponent(session.id)}/advance`,
        {},
      );
      onRefresh(next);
    } catch (e) {
      setError(e instanceof Error ? e.message : '推进庭审失败，请重试。');
    } finally {
      setBusy(false);
    }
  }

  async function submitSpeech(textOverride?: string) {
    const content = (textOverride ?? speech).trim();
    if (!content || busy) return;
    setBusy(true);
    setError('');
    setHoverPose('idle');
    try {
      const afterSpeak = await query<LiveSession>(
        userId,
        `/live-courtroom/sessions/${encodeURIComponent(session.id)}/speak`,
        { speech: content },
      );
      setSpeech('');
      onRefresh(afterSpeak);
      if (afterSpeak.status !== 'completed' && !afterSpeak.next_is_student) {
        const afterAi = await query<LiveSession>(
          userId,
          `/live-courtroom/sessions/${encodeURIComponent(session.id)}/advance`,
          {},
        );
        onRefresh(afterAi);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : '发言提交失败，请重试。');
    } finally {
      setBusy(false);
    }
  }

  const stageProgress = Math.min(100, Math.round((session.turn_index / session.total_turns) * 100));

  return (
    <div className="cr-fullscreen-stage cr-fade-in">
      {/* Full-Viewport Panoramic Courtroom Backdrop */}
      <div className={'cr-backdrop' + (activePortraitRole ? ' blurred' : '')}>
        <CourtPanoramaSVG />
      </div>

      {/* Floating Translucent Top HUD */}
      <header className="cr-fs-hud">
        <div className="cr-fs-hud-left">
          <strong className="cr-fs-title">{session.env.title}</strong>
          <div className="cr-hud-tags">
            <Tag color="gold">{session.current_stage_label}</Tag>
            <Tag color="cyan">你的角色：{ROLE_META[session.student_role].label}</Tag>
            <Tag color="geekblue">第 {Math.min(session.history.length, session.total_turns)} / {session.total_turns} 轮</Tag>
          </div>
        </div>
        <div className="cr-fs-hud-right">
          <div className="cr-fs-progress">
            <Progress percent={stageProgress} showInfo={false} strokeColor="#f59e0b" trailColor="rgba(255,255,255,0.2)" size="small" />
          </div>
          <Space wrap size={6}>
            <Button size="small" ghost onClick={() => { setShowDossier((v) => !v); setShowTranscript(false); }}>
              卷宗
            </Button>
            <Button size="small" ghost onClick={() => { setShowTranscript((v) => !v); setShowDossier(false); }}>
              笔录（{session.history.length}）
            </Button>
            {isCompleted && session.evaluation && (
              <Button size="small" type="primary" onClick={() => setShowEval(true)}>
                查看评价
              </Button>
            )}
            <Button size="small" danger onClick={onExit}>
              退出法庭
            </Button>
          </Space>
        </div>
      </header>

      {error && (
        <div className="cr-fs-error">
          <Alert type="error" message={error} showIcon closable onClose={() => setError('')} />
        </div>
      )}

      {/* Side Overlay Drawers for Dossier / Transcript */}
      {showDossier && (
        <aside className="cr-side-drawer">
          <div className="cr-drawer-head">
            <strong>本案卷宗与核心争点</strong>
            <button type="button" onClick={() => setShowDossier(false)}>✕</button>
          </div>
          <div className="cr-drawer-body">
            <p><strong>涉案罪名：</strong>{session.env.charges.join('、')}</p>
            <p><strong>案情摘要：</strong>{session.env.facts_summary}</p>
            <p><strong>核心争点：</strong>{session.env.core_issues.join('；')}</p>
            <p><strong>公开证据：</strong>{session.env.key_evidence.join('；')}</p>
          </div>
        </aside>
      )}

      {showTranscript && (
        <aside className="cr-side-drawer">
          <div className="cr-drawer-head">
            <strong>本场庭审笔录（{session.history.length} 轮）</strong>
            <button type="button" onClick={() => setShowTranscript(false)}>✕</button>
          </div>
          <div className="cr-drawer-body cr-transcript-list">
            {session.history.map((h) => (
              <div key={h.index} className={'cr-tr-item' + (h.is_student ? ' mine' : '')}>
                <Tag color={h.is_student ? 'green' : 'default'}>
                  {ROLE_META[h.role].label}{h.is_student ? '（你）' : ''}
                </Tag>
                <FormattedCourtSpeech text={h.text} streaming={false} />
              </div>
            ))}
          </div>
        </aside>
      )}

      {/* Active Character Layer with Kinetic Motion-Trail Entry */}
      {activePortraitRole && (
        <div
          key={`${activePortraitRole}-${portraitSide}-${lastTurn?.index ?? 0}-${isStudentTurn ? 'stu' : 'ai'}`}
          className={'cr-fs-actor ' + (portraitSide === 'left' ? 'cr-trail-left' : 'cr-trail-right')}
        >
          <div className={'cr-motion-streaks ' + portraitSide} aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
          <div className={'cr-portrait-wrap' + (activePose !== 'idle' ? ' pose-' + activePose : '')}>
            <StickRolePortrait role={activePortraitRole} side={portraitSide} pose={activePose} />
            <div className="cr-role-plate" style={{ borderColor: ROLE_META[activePortraitRole].accent }}>
              <span className="cr-role-dot" style={{ background: ROLE_META[activePortraitRole].accent }} />
              {ROLE_META[activePortraitRole].label}
              {isStudentTurn && (
                <small>
                  {activePose === 'evidence'
                    ? ' · 举证态势'
                    : activePose === 'law'
                      ? ' · 法理阐释'
                      : activePose === 'rebuttal'
                        ? ' · 强势反驳！'
                        : ' · 你的回合'}
                </small>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Streaming Speech Bubble (Click to skip typing) */}
      {!introClear && lastTurn && (
        <div
          className={
            'cr-fs-dialogue ' +
            (isStudentTurn ? 'compact-top' : portraitSide === 'left' ? 'from-left' : 'from-right')
          }
          onClick={() => { if (streaming) skip(); }}
          title={streaming ? '点击立即显示全文' : undefined}
        >
          <div className="cr-dialogue-header">
            <span className="cr-speaker-badge" style={{ background: ROLE_META[lastTurn.role].accent }}>
              {ROLE_META[lastTurn.role].label}
              {lastTurn.is_student ? ' · 我方发言' : ''}
            </span>
            <span className="cr-stage-mini">
              {streaming ? '正在当庭陈述…（点击跳过）' : session.current_stage_label}
            </span>
          </div>

          <FormattedCourtSpeech text={visibleText} streaming={streaming} />

          {!isCompleted && !isStudentTurn && !streaming && (
            <div className="cr-dialogue-footer">
              <Button type="primary" loading={busy} onClick={() => void advanceAi()}>
                {session.next_role
                  ? `请 ${ROLE_META[session.next_role].label} 发言 →`
                  : '继续庭审 →'}
              </Button>
            </div>
          )}

          {isCompleted && !streaming && session.evaluation && !showEval && (
            <div className="cr-dialogue-footer">
              <Button type="primary" onClick={() => setShowEval(true)}>
                查看本场角色表现评价 →
              </Button>
            </div>
          )}
        </div>
      )}

      {busy && (
        <div className="cr-stage-thinking">
          <Spin size="small" />
          <span>庭审角色正在结合实时交锋思考回应…</span>
        </div>
      )}

      {/* Antigravity-Style Floating Student Input Dock (Bottom) */}
      {isStudentTurn && (
        <section className="cr-fs-student-dock" aria-label="你的发言操作区">
          <div className="cr-dock-head">
            <span className="cr-dock-orb">✦</span>
            <div>
              <strong>轮到你发言（{ROLE_META[session.student_role].label}）</strong>
              <small>悬停不同策略卡片可切换角色动作 · 本轮焦点：{session.next_goal}</small>
            </div>
          </div>

          {session.suggestions.length > 0 && (
            <div className="cr-suggestions-grid">
              {session.suggestions.map((sg, i) => {
                const poseForCard = POSE_BY_INDEX[i] || 'evidence';
                return (
                  <div
                    key={i}
                    className={'cr-suggestion-card' + (hoverPose === poseForCard ? ' hovered' : '')}
                    onMouseEnter={() => setHoverPose(poseForCard)}
                    onMouseLeave={() => setHoverPose('idle')}
                  >
                    <div className="cr-sg-top">
                      <Tag color={i === 0 ? 'blue' : i === 1 ? 'purple' : 'volcano'}>{sg.category}</Tag>
                      <strong className="cr-sg-title">{sg.title}</strong>
                    </div>
                    <p className="cr-sg-speech">{sg.speech}</p>
                    <div className="cr-sg-actions">
                      <Button size="small" onClick={() => setSpeech(sg.speech)}>
                        填入编辑
                      </Button>
                      <Button size="small" type="primary" loading={busy} onClick={() => void submitSpeech(sg.speech)}>
                        直接发言 ↑
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          <form
            className="cr-ag-composer"
            onSubmit={(e) => {
              e.preventDefault();
              void submitSpeech();
            }}
          >
            <Input.TextArea
              className="cr-ag-input"
              aria-label="输入你的当庭发言"
              autoSize={{ minRows: 1, maxRows: 3 }}
              placeholder="输入你自己的当庭发言，或悬停上方策略建议直接发言…"
              value={speech}
              disabled={busy}
              onChange={(e) => setSpeech(e.target.value)}
              onPressEnter={(e) => {
                if (!e.shiftKey) {
                  e.preventDefault();
                  void submitSpeech();
                }
              }}
            />
            <button
              type="submit"
              className="cr-ag-send"
              disabled={busy || speech.trim().length < 2}
              aria-label="发送发言"
            >
              ↑
            </button>
          </form>
        </section>
      )}

      {/* Evaluation Modal Overlay */}
      {isCompleted && session.evaluation && showEval && (
        <EvaluationOverlay
          evaluation={session.evaluation}
          studentRole={session.student_role}
          onReplay={() => {
            setShowEval(false);
            onReplay(session.student_role);
          }}
          onExit={onExit}
          busy={busy}
        />
      )}
    </div>
  );
}

export default function Courtroom() {
  const { userId } = useIdentity();
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();

  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [activeSession, setActiveSession] = useState<LiveSession | null>(null);
  const [caseOptions, setCaseOptions] = useState<CaseOption[]>([]);
  const [selectedCaseId, setSelectedCaseId] = useState<string>('');
  const [liveCasePayload, setLiveCasePayload] = useState<{ title: string; text: string } | null>(null);
  const [customText, setCustomText] = useState('');
  const [studentRole, setStudentRole] = useState<'prosecutor' | 'defender'>('defender');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function loadLobby() {
    try {
      const [hist, lib] = await Promise.all([
        query<{ items: SessionSummary[] }>(userId, '/live-courtroom/sessions'),
        query<{ chapters: { number: number; title: string; cases: { id: string; title: string }[] }[] }>(
          userId,
          '/material-course/cases',
        ),
      ]);
      setSessions(hist.items);
      const opts: CaseOption[] = [];
      for (const ch of lib.chapters) {
        for (const cs of ch.cases) {
          opts.push({ id: cs.id, title: cs.title, chapter_number: ch.number, chapter_title: ch.title });
        }
      }
      setCaseOptions(opts);
    } catch (e) {
      setError(e instanceof Error ? e.message : '加载模拟法庭数据失败。');
    }
  }

  useEffect(() => {
    void loadLobby();
  }, [userId]);

  useEffect(() => {
    const src = params.get('source');
    const cid = params.get('case_id');
    if (src === 'case' && cid) {
      setSelectedCaseId(cid);
      setLiveCasePayload(null);
    } else if (src === 'live') {
      try {
        const raw = sessionStorage.getItem(LIVE_CASE_STORAGE_KEY);
        if (raw) {
          const parsed = JSON.parse(raw) as { title: string; text: string };
          if (parsed.text) setLiveCasePayload(parsed);
        }
      } catch {
        // ignore storage errors
      }
    }
  }, [params]);

  useEffect(() => {
    if (!id) {
      setActiveSession(null);
      return;
    }
    let active = true;
    setBusy(true);
    setError('');
    query<LiveSession>(userId, `/live-courtroom/sessions/${encodeURIComponent(id)}`)
      .then((s) => {
        if (active) setActiveSession(s);
      })
      .catch((e) => {
        if (active) setError(e instanceof Error ? e.message : '读取庭审记录失败。');
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [id, userId]);

  const selectedCaseMeta = useMemo(
    () => caseOptions.find((c) => c.id === selectedCaseId),
    [caseOptions, selectedCaseId],
  );

  async function launchTrial(body: Record<string, unknown>) {
    setBusy(true);
    setError('');
    try {
      const created = await query<LiveSession>(userId, '/live-courtroom/sessions', body);
      setActiveSession(created);
      navigate(`/courtroom/${created.id}`);
      void loadLobby();
    } catch (e) {
      setError(e instanceof Error ? e.message : '启动模拟法庭失败，请稍后重试。');
    } finally {
      setBusy(false);
    }
  }

  function startFromForm() {
    if (liveCasePayload) {
      void launchTrial({
        student_role: studentRole,
        source_kind: 'live_case',
        title: liveCasePayload.title,
        case_text: liveCasePayload.text,
      });
    } else if (selectedCaseId) {
      void launchTrial({
        student_role: studentRole,
        source_kind: 'case_library',
        case_id: selectedCaseId,
      });
    } else if (customText.trim()) {
      void launchTrial({
        student_role: studentRole,
        source_kind: 'custom',
        title: '自定义刑事案例模拟庭审',
        case_text: customText.trim(),
      });
    }
  }

  function exitToLobby() {
    setActiveSession(null);
    setParams({});
    navigate('/courtroom');
    void loadLobby();
  }

  if (activeSession) {
    return (
      <LiveStage
        session={activeSession}
        onRefresh={(next) => setActiveSession(next)}
        onExit={exitToLobby}
        onReplay={(role) =>
          void launchTrial({
            student_role: role,
            source_kind: 'replay',
            replay_session_id: activeSession.id,
          })
        }
      />
    );
  }

  return (
    <section className="cr-page">
      <div className="cr-hero-panorama cr-fade-in">
        <CourtPanoramaSVG />
        <div className="cr-hero-overlay">
          <div className="cr-hero-eyebrow">INTERACTIVE CRIMINAL COURTROOM</div>
          <h1>05 · 模拟法庭</h1>
          <p>
            选择案例并确定出庭角色后，将自动收起侧栏并以全屏全景法庭画面开庭，由多智能体实时推演控辩对抗与裁判。
          </p>
        </div>
      </div>

      {error && <Alert type="error" message={error} showIcon style={{ margin: '14px 0' }} />}

      <Card className="cr-lobby-card" title="开启全新实时模拟庭审">
        {liveCasePayload ? (
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 14 }}
            message={`已载入来自「案例分析」的实时案例：${liveCasePayload.title}`}
            description="点击下方「全屏开庭 · 进入全景模拟」即可由大模型构建本案多智能体庭审环境。"
            action={
              <Button size="small" onClick={() => setLiveCasePayload(null)}>
                改选其他案例
              </Button>
            }
          />
        ) : (
          <div className="cr-form-grid">
            <div className="cr-form-row">
              <label className="cr-label">从「案例资料」选择本场审判案件（共 {caseOptions.length} 篇权威案例）</label>
              <Select
                showSearch
                allowClear
                style={{ width: '100%' }}
                optionFilterProp="label"
                placeholder="搜索或选择一篇权威案例（也可从「案例资料」或「案例分析」直接跳转）"
                value={selectedCaseId || undefined}
                onChange={(v) => setSelectedCaseId(v || '')}
                options={caseOptions.map((c) => ({
                  value: c.id,
                  label: `第${c.chapter_number}章 ${c.chapter_title} · ${c.title}`,
                }))}
              />
            </div>

            {!selectedCaseId && (
              <div className="cr-form-row">
                <label className="cr-label">或直接粘贴自定义案情材料</label>
                <Input.TextArea
                  rows={3}
                  value={customText}
                  onChange={(e) => setCustomText(e.target.value)}
                  placeholder="粘贴案情经过、涉案事实与争议焦点，大模型将自动构建法庭环境…"
                />
              </div>
            )}
          </div>
        )}

        <div className="cr-role-picker">
          <span className="cr-label">选择你的出庭角色：</span>
          <div className="cr-role-cards">
            {(['defender', 'prosecutor'] as const).map((r) => (
              <button
                key={r}
                type="button"
                className={'cr-role-choice' + (studentRole === r ? ' active' : '')}
                onClick={() => setStudentRole(r)}
              >
                <div className="cr-role-mini-portrait">
                  <StickRolePortrait role={r} side="left" />
                </div>
                <div className="cr-role-choice-copy">
                  <strong>{ROLE_META[r].label}</strong>
                  <small>{r === 'defender' ? '提出无罪/罪轻辩护、质证控方证据' : '宣读起诉指控、举证反驳辩方观点'}</small>
                </div>
              </button>
            ))}
          </div>
        </div>

        <div className="cr-launch-bar">
          <Button
            type="primary"
            size="large"
            loading={busy}
            disabled={!liveCasePayload && !selectedCaseId && !customText.trim()}
            onClick={startFromForm}
          >
            {busy ? '正在构建法庭环境并请审判长入席…' : '全屏开庭 · 进入全景模拟 →'}
          </Button>
          {selectedCaseMeta && (
            <span className="cr-selected-hint">当前已选：{selectedCaseMeta.title}</span>
          )}
        </div>
      </Card>

      <Card className="cr-lobby-card" title={`我的模拟庭审记录（${sessions.length}）`}>
        {sessions.length === 0 ? (
          <Empty description="尚未完成过模拟庭审，选择上方案例开启你的第一场实战吧" />
        ) : (
          <div className="cr-history-list">
            {sessions.map((s) => (
              <div key={s.id} className="cr-history-row">
                <div className="cr-history-info">
                  <div className="cr-history-title">
                    <strong>{s.title}</strong>
                    <Tag color={s.status === 'completed' ? 'green' : 'processing'}>
                      {s.status === 'completed' ? '已宣判结案' : '进行中'}
                    </Tag>
                    <Tag color="cyan">扮演：{ROLE_META[s.student_role].label}</Tag>
                    {typeof s.score === 'number' && (
                      <Tag color="gold">
                        评价 {s.score} 分 · {s.grade}
                      </Tag>
                    )}
                  </div>
                  <div className="cr-history-sub">
                    {s.charges.length > 0 && <span>涉罪：{s.charges.join('、')} · </span>}
                    <span>共 {s.turn_count} 轮庭审交互 · </span>
                    <span>{new Date(s.updated_at).toLocaleString('zh-CN')}</span>
                  </div>
                </div>
                <Space wrap>
                  <Button size="small" onClick={() => navigate(`/courtroom/${s.id}`)}>
                    {s.status === 'completed' ? '查看笔录与评价' : '继续庭审'}
                  </Button>
                  <Button
                    size="small"
                    type="primary"
                    ghost
                    loading={busy}
                    onClick={() =>
                      void launchTrial({
                        student_role: studentRole,
                        source_kind: 'replay',
                        replay_session_id: s.id,
                      })
                    }
                  >
                    以此案重新模拟 ↻
                  </Button>
                </Space>
              </div>
            ))}
          </div>
        )}
      </Card>
    </section>
  );
}
