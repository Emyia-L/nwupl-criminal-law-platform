import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { Link, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
import { Alert, Button, Card, Empty } from 'antd';
import { getSystemStatus, type SystemStatus } from './api/client';
import { StudyPage, HistoryPage } from './pages/StudyPage';
import { hubRequest } from './api/classroom';
import ClassroomPage from './pages/ClassroomPage';
import Reviews from './pages/Reviews';
import Courtroom from './pages/Courtroom';
import AnalysisPage from './pages/AnalysisPage';
import ResearchPage from './pages/ResearchPage';
import SessionCheck from './pages/SessionCheck';
import { CasesPage } from './pages/ContentPages';
import BrandLandingPage from './pages/BrandLandingPage';
import { useIdentity } from './identity';
import AssistantBubble from './components/AssistantBubble';
import AncientOpening, { type OpeningStage } from './components/AncientOpening';
import AuthModal from './components/AuthModal';

const navigation = [
  { path: '/', label: '古籍总目', mark: '卷' },
  { path: '/classes', label: '班级管理', studentLabel: '我的班级', mark: '班' },
  { path: '/learn', label: '罪名学习', mark: '壹' },
  { path: '/cases', label: '案例资料', mark: '贰' },
  { path: '/analysis', label: '案例分析', mark: '叁' },
  { path: '/sources', label: '法律检索', mark: '肆' },
  { path: '/courtroom', label: '模拟法庭', mark: '伍' },
  { path: '/reviews', label: '训练复盘', mark: '陆' },
  { path: '/learning', label: '学习记录', mark: '柒' },
];

function WorkspaceStatusPage() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    getSystemStatus(controller.signal)
      .then(setStatus)
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) {
          setStatus(null);
          setError(reason instanceof Error ? reason.message : '服务连接失败，请重试。');
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [attempt]);

  return (
    <Card
      className="connection-card"
      title="典籍平台服务状态"
      extra={
        <Button size="small" loading={loading} onClick={() => setAttempt((v) => v + 1)}>
          刷新状态
        </Button>
      }
    >
      {error ? (
        <Alert type="warning" title="服务暂时未连接" description={error} showIcon />
      ) : (
        <>
          <div className="status-line">
            <span>教学后台服务</span>
            <strong data-testid="api-status">
              <i className={status ? 'dot ready' : 'dot'} />
              {loading ? '正在连接' : status ? '运行正常' : '未连接'}
            </strong>
          </div>
          <div className="status-line">
            <span>课程数据服务</span>
            <strong data-testid="db-status">
              <i className={status?.database.status === 'ok' ? 'dot ready' : 'dot'} />
              {loading ? '正在检查' : status?.database.status === 'ok' ? '已就绪' : '尚未就绪'}
            </strong>
          </div>
          <div className="status-line">
            <span>大模型智析服务</span>
            <span className="quiet">已接入</span>
          </div>
        </>
      )}
    </Card>
  );
}

function NotFound() {
  return (
    <Card className="module-placeholder">
      <Empty description="未寻得此卷书页">
        <Link to="/">返回古籍总目</Link>
      </Empty>
    </Card>
  );
}

function ProtectedGate({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  const { identity, loading, openAuthModal } = useIdentity();
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    if (!loading && !identity) {
      const dest = location.pathname + location.search;
      openAuthModal('code_login', `使用「${label}」功能前，请先登录或注册账号`, () => {
        navigate(dest);
      });
    }
  }, [loading, identity, label, location.pathname, location.search, openAuthModal, navigate]);

  if (loading) {
    return <div className="codex-loading-tip">正在展卷核验身份…</div>;
  }
  if (!identity) {
    return <BrandLandingPage />;
  }
  return <>{children}</>;
}

const OPENING_SEEN_KEY = 'nwupl_codex_opening_seen_v2';

export default function App() {
  const location = useLocation();
  const navigate = useNavigate();
  const { userId, identity, loading, logout, openAuthModal, requireAuth, error: identityError } =
    useIdentity();
  const [logoutError, setLogoutError] = useState('');
  const [inviteCount, setInviteCount] = useState(0);

  // Determine whether to run the fullscreen 3s ancient codex opening on entry
  const shouldPlayInitial = (() => {
    if (location.pathname !== '/') return false;
    try {
      return !sessionStorage.getItem(OPENING_SEEN_KEY);
    } catch {
      return true;
    }
  })();

  const [playKey, setPlayKey] = useState<number>(shouldPlayInitial ? 1 : 0);
  const [openingStage, setOpeningStage] = useState<OpeningStage>(
    shouldPlayInitial ? 'codex' : 'finished',
  );

  const handleStageChange = useCallback((stage: OpeningStage) => {
    setOpeningStage(stage);
    if (stage === 'finished') {
      try {
        sessionStorage.setItem(OPENING_SEEN_KEY, '1');
      } catch {
        // ignore
      }
    }
  }, []);

  const replayOpening = useCallback(() => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
    setOpeningStage('codex');
    setPlayKey((k) => (k <= 0 ? 1 : k + 1));
  }, []);

  useEffect(() => {
    if (!userId || identity?.role !== 'student') {
      setInviteCount(0);
      return;
    }
    let active = true;
    const poll = () => {
      hubRequest<unknown[]>('/classroom-hub/my-invites')
        .then((rows) => {
          if (active) setInviteCount(rows.length);
        })
        .catch(() => {});
    };
    poll();
    const timer = window.setInterval(poll, 10000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [userId, identity?.role]);

  const teacher = identity?.role === 'teacher';
  const menu = navigation.map((item) => ({
    ...item,
    displayLabel: !teacher && item.studentLabel ? item.studentLabel : item.label,
  }));

  const current = location.pathname.startsWith('/dev/session-check')
    ? { displayLabel: '系统自检' }
    : menu.find(
        (item) =>
          item.path !== '/' &&
          (location.pathname === item.path || location.pathname.startsWith(item.path + '/')),
      ) || menu[0];

  const shellStageClass =
    openingStage === 'codex'
      ? 'shell-during-codex'
      : openingStage === 'leaping'
        ? 'shell-during-leap'
        : 'shell-revealed';

  return (
    <div className={`app-shell ${shellStageClass}`}>
      <a className="skip-link" href="#main-content">
        跳到主要内容
      </a>

      {/* Fullscreen 3s Ancient Book Xiezhi + NWUPL Spirit Calligraphy Opening */}
      {playKey > 0 && openingStage !== 'finished' && (
        <AncientOpening playKey={playKey} onStageChange={handleStageChange} />
      )}

      {/* Ancient Bamboo-Slip & Cinnabar Left Navigation Sidebar */}
      <aside className="sidebar">
        <img className="sidebar-xiezhi-bg" src="/xiezhi-woodblock-cinnabar.png" alt="" aria-hidden="true" />
        <Link className="brand" to="/" aria-label="刑法智析古籍总目">
          <img className="brand-emblem" src="/nwupl-emblem.png" alt="西北政法大学校徽" />
          <div className="brand-copy">
            <span>刑法智析</span>
            <small>西北政法大学 · 刑法典籍</small>
          </div>
        </Link>

        <div className="sidebar-label">典籍书目 · 教学诸馆</div>

        <nav aria-label="主要导航">
          {menu.map((item) => (
            <NavLink
              key={item.path}
              to={item.path}
              end={item.path === '/'}
              className={({ isActive }) => (isActive ? 'nav-item active' : 'nav-item')}
              onClick={(e) => {
                if (item.path !== '/' && !identity) {
                  e.preventDefault();
                  requireAuth(`使用「${item.displayLabel}」功能前，请先登录或注册账号`, () => {
                    navigate(item.path);
                  });
                }
              }}
            >
              <span className="nav-mark" aria-hidden="true">
                {item.mark}
              </span>
              <span>{item.displayLabel}</span>
              {item.path === '/classes' && inviteCount > 0 && (
                <span className="nav-invite-pill">{inviteCount} 邀</span>
              )}
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-xiezhi-seal">
            <img src="/xiezhi-woodblock-cinnabar.png" alt="丹朱獬豸印" />
            <div>
              <strong>严谨 · 求实 · 文明 · 公正</strong>
              <span>獬豸明法 · 丹砂司直</span>
            </div>
          </div>
          <p>西北政法大学刑法分论古籍风智能教学与实训平台</p>
          <span className="version-label">NWUPL · CODEX XIEZHI</span>
        </div>
      </aside>

      <div className="main-shell">
        <header className="topbar">
          <div className="topbar-crumb">
            <span className="topbar-seal" aria-hidden="true">
              獬豸
            </span>
            <span className="topbar-school">西北政法大学</span>
            <span className="breadcrumb-divider">·</span>
            <span className="quiet">刑法智析典籍卷</span>
            <span className="breadcrumb-divider">/</span>
            <strong>{current.displayLabel}</strong>
          </div>

          <div className="topbar-right">
            {inviteCount > 0 && (
              <Link className="pending-notice" aria-live="polite" to="/classes">
                收到 {inviteCount} 封班级入班邀请
              </Link>
            )}

            {loading ? (
              <span className="quiet">核验名册中…</span>
            ) : identity ? (
              <>
                <span className="user-badge">
                  {teacher ? '讲席教师' : '研习学子'} · {identity.display_name}
                </span>
                <Button
                  size="small"
                  onClick={() => openAuthModal('security', '管理绑定手机号、电子邮箱或通过验证码修改密码')}
                >
                  账号与改密
                </Button>
                <Button
                  size="small"
                  onClick={() => void logout().catch((e) => setLogoutError(String(e)))}
                >
                  退出
                </Button>
              </>
            ) : (
              <>
                <span className="guest-slip">游客阅览中</span>
                <button
                  type="button"
                  className="topbar-codex-btn"
                  onClick={() => openAuthModal('code_login', '支持手机号或电子邮箱接收验证码登录')}
                >
                  登录
                </button>
                <button
                  type="button"
                  className="topbar-codex-btn primary"
                  onClick={() => openAuthModal('register', '注册时请绑定手机号与电子邮箱')}
                >
                  注册入馆
                </button>
              </>
            )}
          </div>
        </header>

        <main id="main-content" tabIndex={-1}>
          {logoutError && <p role="alert">{logoutError}</p>}
          {identityError && (
            <Alert type="warning" title={identityError} style={{ marginBottom: 14 }} />
          )}

          <Routes key={userId || 'guest'}>
            <Route path="/" element={<BrandLandingPage onReplayOpening={replayOpening} />} />
            <Route
              path="/classes"
              element={
                <ProtectedGate label="班级管理">
                  <ClassroomPage />
                </ProtectedGate>
              }
            />
            <Route path="/workspace" element={<WorkspaceStatusPage />} />
            <Route
              path="/learn/:crimeId?"
              element={
                <ProtectedGate label="罪名学习">
                  <StudyPage />
                </ProtectedGate>
              }
            />
            <Route
              path="/cases/*"
              element={
                <ProtectedGate label="案例资料">
                  <CasesPage />
                </ProtectedGate>
              }
            />
            <Route
              path="/analysis/:analysisId?"
              element={
                <ProtectedGate label="案例分析">
                  <AnalysisPage />
                </ProtectedGate>
              }
            />
            <Route
              path="/sources/*"
              element={
                <ProtectedGate label="法律检索">
                  <ResearchPage />
                </ProtectedGate>
              }
            />
            <Route
              path="/courtroom/:id?"
              element={
                <ProtectedGate label="模拟法庭">
                  <Courtroom />
                </ProtectedGate>
              }
            />
            <Route
              path="/reviews/:id?"
              element={
                <ProtectedGate label="训练复盘">
                  <Reviews />
                </ProtectedGate>
              }
            />
            <Route
              path="/learning"
              element={
                <ProtectedGate label="学习记录">
                  <HistoryPage />
                </ProtectedGate>
              }
            />
            <Route path="/dev/session-check" element={<SessionCheck />} />
            <Route path="*" element={<NotFound />} />
          </Routes>

          <footer className="page-footer">
            <span>
              西北政法大学 · 刑法智析典籍平台 · <Link to="/dev/session-check">系统自检</Link>
            </span>
            <span>教学辅助与法律信息实训工具，分析结论需结合完整案件事实与现行有效法律依据核验。</span>
          </footer>
        </main>
      </div>

      {/* Bottom-Right Curled Cinnabar Little Xiezhi AI Assistant */}
      <AssistantBubble hiddenDuringOpening={openingStage !== 'finished'} />

      {/* Phone + Email OTP Login / Dual-Bind Register / Password Change Modal */}
      <AuthModal />
    </div>
  );
}
