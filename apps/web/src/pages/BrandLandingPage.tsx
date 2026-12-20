import { useEffect, useRef, useState, type MouseEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { useIdentity } from '../identity';
import './brand-landing.css';

function useScrollReveal() {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const root = containerRef.current;
    if (!root) return;
    const targets = Array.from(root.querySelectorAll<HTMLElement>('[data-reveal]'));
    if (!('IntersectionObserver' in window)) {
      targets.forEach((el) => el.classList.add('is-visible'));
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-visible');
          }
        });
      },
      { threshold: 0.08, rootMargin: '0px 0px -24px 0px' },
    );
    targets.forEach((el) => observer.observe(el));
    return () => observer.disconnect();
  }, []);

  return containerRef;
}

const FEATURED_CHAPTERS = [
  { id: 'chapter.2', num: '贰', title: '危害国家安全罪', count: '12 罪', to: '/learn?chapter=chapter.2' },
  { id: 'chapter.3', num: '叁', title: '危害公共安全罪', count: '54 罪', to: '/learn?chapter=chapter.3' },
  { id: 'chapter.4', num: '肆', title: '破坏市场经济秩序罪', count: '103 罪', to: '/learn?chapter=chapter.4' },
  { id: 'chapter.5', num: '伍', title: '侵犯公民人身权利罪', count: '38 罪', to: '/learn?chapter=chapter.5' },
  { id: 'chapter.6', num: '陆', title: '侵犯财产罪', count: '13 罪', to: '/learn?chapter=chapter.6' },
  { id: 'chapter.9', num: '玖', title: '贪污贿赂罪', count: '16 罪', to: '/learn?chapter=chapter.9' },
];

const AUTHORITATIVE_PLATFORMS = [
  { name: '国家法律法规数据库', tag: '权威法源', desc: '现行刑法条文、修正案与立法原意直连检索', q: '中华人民共和国刑法' },
  { name: '北大法宝', tag: '案例法规优先', desc: '司法解释、部门规范性文件与典型判例参照', q: '刑事司法解释' },
  { name: '中国知网', tag: '学术文献优先', desc: '刑法分论核心期刊专题论文与教义学争点导读', q: '刑法分论构成要件' },
  { name: '中国裁判文书网', tag: '实务裁判', desc: '真实生效刑事裁判文书、控辩焦点与量刑说理', q: '刑事判决书' },
];

export default function BrandLandingPage({ onReplayOpening }: { onReplayOpening?: () => void }) {
  const { identity, requireAuth } = useIdentity();
  const navigate = useNavigate();
  const rootRef = useScrollReveal();
  const [quickQuery, setQuickQuery] = useState('');

  const isTeacher = identity?.role === 'teacher';

  function goModule(e: MouseEvent, to: string, label: string) {
    e.preventDefault();
    requireAuth(`使用「${label}」功能前，请先登录或注册账号`, () => {
      navigate(to);
    });
  }

  return (
    <div ref={rootRef} className="dpm-home">
      {/* =====================================================================
          CODEX HEADER PLAQUE (卷首竹简丹砂题名匾)
         ===================================================================== */}
      <section className="codex-hero-banner is-visible" data-reveal="up" aria-label="刑法智析卷首总目">
        <div className="codex-hero-inner">
          <div className="codex-hero-left">
            <div className="codex-hero-tags">
              <span className="codex-cinnabar-tag">西北政法大学</span>
              <span className="codex-bamboo-tag">獬豸司直 · 刑法分论典籍馆</span>
            </div>
            <h1 className="codex-hero-title">
              刑法智析
              <span className="codex-title-seal">明法</span>
            </h1>
            <p className="codex-hero-desc">
              承古籍善本「獬豸辨曲直」之法脉，融西法大「严谨、求实、文明、公正」之精神。贯通罪名精读、典案镜鉴、四大权威法源检索、全屏模拟法庭与师生班级任务包互动。
            </p>
            <div className="codex-hero-actions">
              <a
                href="/learn"
                className="dpm-crimson-btn"
                onClick={(e) => goModule(e, '/learn', '罪名学习')}
              >
                展卷研读 · 罪名学习 ↗
              </a>
              <a
                href="/classes"
                className="dpm-outline-btn"
                onClick={(e) => goModule(e, '/classes', isTeacher ? '班级管理' : '我的班级')}
              >
                {isTeacher ? '进入班级管理与AI课件 →' : '进入我的班级与任务包 →'}
              </a>
              {onReplayOpening && (
                <button type="button" className="codex-replay-btn" onClick={onReplayOpening}>
                  重演古籍獬豸开场 ↻
                </button>
              )}
            </div>
          </div>

          <div className="codex-hero-illustration" aria-hidden="true">
            <img src="/xiezhi-woodblock-ink.png" alt="" className="codex-hero-beast" />
            <div className="codex-hero-calligraphy">
              <span>严谨求实</span>
              <span>文明公正</span>
            </div>
          </div>
        </div>
      </section>

      {/* =====================================================================
          PAVILION I: 辨法明罪 · 罪名学习 (/learn)
         ===================================================================== */}
      <section className="dpm-pavilion is-visible" data-reveal="up" aria-label="第一卷 罪名学习">
        <div className="dpm-pavilion-card split-left">
          <div className="dpm-vertical-plaque">
            <span className="dpm-plaque-num">第一卷</span>
            <strong>辨法明罪</strong>
          </div>

          <div className="dpm-pavilion-main">
            <div className="dpm-pavilion-head">
              <div>
                <span className="dpm-kicker">卷壹 · 刑法分论十一章全编</span>
                <h2>罪名学习 · 法条原文与四维精讲</h2>
              </div>
              <a
                href="/learn"
                className="dpm-crimson-btn"
                onClick={(e) => goModule(e, '/learn', '罪名学习')}
              >
                进入罪名学习馆 ↗
              </a>
            </div>

            <p className="dpm-pavilion-lead">
              系统编纂刑法分论全部 <strong>11 章、364 个罪名专题</strong>。点选任一罪名先读未拆解法条原文，再按「专题精讲」「核心要点」「理论阐释」「规范条文与释义」逐卷研习。
            </p>

            <div className="dpm-stats-ribbon">
              <div><strong>11</strong><span>分论大章</span></div>
              <div><strong>364</strong><span>罪名专题</span></div>
              <div><strong>127</strong><span>理论要点对照</span></div>
              <div><strong>369</strong><span>分则条文释义</span></div>
            </div>

            <div className="dpm-chapter-scroll-grid">
              {FEATURED_CHAPTERS.map((ch) => (
                <a
                  key={ch.id}
                  href={ch.to}
                  className="dpm-chapter-tablet"
                  onClick={(e) => goModule(e, ch.to, ch.title)}
                >
                  <span className="dpm-tablet-num">卷{ch.num}</span>
                  <div className="dpm-tablet-body">
                    <strong>{ch.title}</strong>
                    <small>{ch.count} · 直达研读</small>
                  </div>
                  <span className="dpm-tablet-arrow">→</span>
                </a>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* =====================================================================
          PAVILION II: 典案镜鉴 · 案例资料 (/cases) & 案例分析 (/analysis)
         ===================================================================== */}
      <section className="dpm-twin-pavilions" aria-label="第二卷 典案与实务分析">
        <article className="dpm-scroll-panel" data-reveal="left">
          <div className="dpm-panel-ornament">
            <span className="dpm-seal-mini">典案</span>
            <span className="dpm-kicker">卷贰 · 权威案例汇编</span>
          </div>
          <h2>案例资料库 · 八十五篇指导与典型案例</h2>
          <p>
            建立「分论大罪 → 具体个罪 → 权威案例」三级精读索引，完整呈现裁判要点与法理阐释，并与罪名学习、模拟法庭、教学任务包双向贯通。
          </p>
          <ul className="dpm-feature-list">
            <li>按第 1—11 章及个罪简签精准筛选对应权威判例</li>
            <li>从案例一键跳回个罪教学，或直接载入全屏模拟法庭开庭</li>
          </ul>
          <div className="dpm-panel-footer">
            <a
              href="/cases"
              className="dpm-outline-btn"
              onClick={(e) => goModule(e, '/cases', '案例资料')}
            >
              阅览案例资料库 →
            </a>
          </div>
        </article>

        <article className="dpm-scroll-panel crimson-theme" data-reveal="right">
          <div className="dpm-panel-ornament">
            <span className="dpm-seal-mini gold">听断</span>
            <span className="dpm-kicker gold-text">卷叁 · 实时新发案情</span>
          </div>
          <h2>案例分析 · 全网实时新发案情抓取</h2>
          <p>
            连接公开法治资讯与权威裁判渠道，支持一键抓取近期新发刑事案件或按罪名定向搜集，自动提炼涉罪签章、案情经过与审判要点，教师可一键收入教学任务包。
          </p>
          <ul className="dpm-feature-list light">
            <li>自动标注实务争议特征签章，直连原站核查出处</li>
            <li>抓取所得实时案情可转化为模拟法庭多智能体推演环境</li>
          </ul>
          <div className="dpm-panel-footer">
            <a
              href="/analysis"
              className="dpm-gold-btn"
              onClick={(e) => goModule(e, '/analysis', '案例分析')}
            >
              开启实时案例抓取 ↗
            </a>
          </div>
        </article>
      </section>

      {/* =====================================================================
          PAVILION III: 寻章稽典 · 法律检索 (/sources)
         ===================================================================== */}
      <section className="dpm-pavilion" data-reveal="up" aria-label="第三卷 权威法律检索">
        <div className="dpm-research-palace">
          <div className="dpm-research-header">
            <div>
              <span className="dpm-kicker">卷肆 · 四大权威法律平台联动</span>
              <h2>寻章稽典 · 法规文献智能抓取与标注</h2>
              <p>
                直连国家法律法规数据库、北大法宝、中国知网与中国裁判文书网，AI 自动抓取最新法律修正文本与专题论文，支持教师一键加入课堂教学任务包与 AI 课件素材。
              </p>
            </div>
            <form
              className="dpm-quick-search"
              onSubmit={(e) => {
                e.preventDefault();
                const q = quickQuery.trim();
                const dest = q ? `/sources?q=${encodeURIComponent(q)}` : '/sources';
                requireAuth('使用「法律检索」功能前，请先登录或注册账号', () => navigate(dest));
              }}
            >
              <input
                type="text"
                value={quickQuery}
                onChange={(e) => setQuickQuery(e.target.value)}
                placeholder="输入罪名、修正案或法学专题检索…"
                aria-label="输入法源检索词"
              />
              <button type="submit">寻章检索 ↗</button>
            </form>
          </div>

          <div className="dpm-db-pillars">
            {AUTHORITATIVE_PLATFORMS.map((db, idx) => {
              const dest = `/sources?q=${encodeURIComponent(db.q)}`;
              return (
                <a
                  key={db.name}
                  href={dest}
                  className="dpm-db-pillar"
                  style={{ transitionDelay: `${idx * 60}ms` }}
                  onClick={(e) => goModule(e, dest, `法律检索 · ${db.name}`)}
                >
                  <span className="dpm-db-tag">{db.tag}</span>
                  <h3>{db.name}</h3>
                  <p>{db.desc}</p>
                  <span className="dpm-db-go">前往抓取与检索 →</span>
                </a>
              );
            })}
          </div>
        </div>
      </section>

      {/* =====================================================================
          PAVILION IV: 丹墀听讼 · 模拟法庭 (/courtroom) & 训练复盘 (/reviews)
         ===================================================================== */}
      <section className="dpm-pavilion" data-reveal="up" aria-label="第四卷 全屏模拟法庭">
        <div className="dpm-court-banner">
          <img
            src="/xiezhi-woodblock-cinnabar.png"
            alt=""
            aria-hidden="true"
            className="dpm-court-xiezhi-watermark"
          />
          <div className="dpm-court-content">
            <div className="dpm-vertical-plaque gold">
              <span className="dpm-plaque-num">第五卷</span>
              <strong>丹墀听讼</strong>
            </div>
            <div className="dpm-court-copy">
              <span className="dpm-kicker gold-text">卷伍 · 全屏全景刑事审判庭</span>
              <h2>全屏模拟法庭 · 多智能体实时控辩推演</h2>
              <p>
                选择任意权威判例、实时抓取案件或课堂任务包指定案件，全屏沉浸式开庭。审判长、公诉人、辩护人、证人多智能体实时思考交锋，提供三类策略建议与姿态切换，庭后即时生成角色表现评价。
              </p>
              <div className="dpm-court-actions">
                <a
                  href="/courtroom"
                  className="dpm-gold-btn"
                  onClick={(e) => goModule(e, '/courtroom', '模拟法庭')}
                >
                  升堂开庭 · 进入模拟法庭 ↗
                </a>
                <a
                  href="/reviews"
                  className="dpm-ghost-light-btn"
                  onClick={(e) => goModule(e, '/reviews', '训练复盘')}
                >
                  查阅训练复盘 →
                </a>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* =====================================================================
          PAVILION V: 杏坛讲席 · 班级管理、教学任务包与学习档案
         ===================================================================== */}
      <section className="dpm-pavilion" data-reveal="up" aria-label="第六卷 班级互动与学习档案">
        <div className="dpm-section-divider">
          <span />
          <strong>杏坛讲席 · 师生班级互动、课件就地放映与教学任务包</strong>
          <span />
        </div>
        <div className="dpm-academy-grid">
          <a
            href="/classes"
            className="dpm-academy-card"
            onClick={(e) => goModule(e, '/classes', '班级管理与课堂互动')}
          >
            <span className="dpm-academy-mark">班</span>
            <div>
              <h3>{isTeacher ? '班级管理与教学任务中心' : '我的班级与教学任务包'}</h3>
              <p>
                {isTeacher
                  ? '设立管理班级、邀请学生入班、上传或 AI 生成教学 PPT 就地放映、编撰教学任务包并统计完成进度。'
                  : '接收班级邀请、站内直接放映阅览 PPT/Word/PDF 课件、与老师消息互动并打卡完成教学任务包。'}
              </p>
            </div>
          </a>

          <a
            href="/learning"
            className="dpm-academy-card"
            onClick={(e) => goModule(e, '/learning', '学习记录')}
          >
            <span className="dpm-academy-mark">录</span>
            <div>
              <h3>个人研习记录</h3>
              <p>回溯历史问答、随堂练习与错题复习建议，持续夯实刑法分论体系。</p>
            </div>
          </a>

          <a
            href="/reviews"
            className="dpm-academy-card"
            onClick={(e) => goModule(e, '/reviews', '训练复盘')}
          >
            <span className="dpm-academy-mark">鉴</span>
            <div>
              <h3>模拟庭审复盘档案</h3>
              <p>审阅历次模拟法庭出庭发言定位、角色维度评分与改进建议。</p>
            </div>
          </a>
        </div>
      </section>
    </div>
  );
}
