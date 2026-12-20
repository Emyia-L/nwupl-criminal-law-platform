import { useEffect, useState } from 'react';
import { Button, Space } from 'antd';

export interface SlideItem {
  index: number;
  title: string;
  bullets: string[];
  speaker_notes?: string;
  task_prompt?: string;
}

export interface DocSection {
  heading: string;
  paragraphs: string[];
}

export interface PdfPageItem {
  index: number;
  text: string;
}

export interface PreviewPayload {
  format?: 'slides' | 'document' | 'pdf';
  slide_count?: number;
  slides?: SlideItem[];
  section_count?: number;
  sections?: DocSection[];
  page_count?: number;
  inline_pdf?: boolean;
  pages?: PdfPageItem[];
  subtitle?: string;
}

export default function InAppFileViewer({
  title,
  kind,
  filename,
  payload,
  rawUrl,
  downloadUrl,
  onClose,
}: {
  title: string;
  kind: string;
  filename?: string;
  payload: PreviewPayload;
  rawUrl?: string;
  downloadUrl?: string;
  onClose?: () => void;
}) {
  const [slideIdx, setSlideIdx] = useState(0);
  const [fullscreen, setFullscreen] = useState(false);
  const [pdfMode, setPdfMode] = useState<'embed' | 'text'>('embed');
  const [activeSec, setActiveSec] = useState(0);

  const slides = payload.slides || [];
  const sections = payload.sections || [];
  const pages = payload.pages || [];

  useEffect(() => {
    setSlideIdx(0);
    setActiveSec(0);
  }, [title, payload]);

  useEffect(() => {
    if (payload.format !== 'slides' && kind !== 'ppt' && kind !== 'ai_ppt') return;
    function onKey(e: KeyboardEvent) {
      if (e.key === 'ArrowRight' || e.key === 'PageDown') {
        setSlideIdx((i) => Math.min(slides.length - 1, i + 1));
      } else if (e.key === 'ArrowLeft' || e.key === 'PageUp') {
        setSlideIdx((i) => Math.max(0, i - 1));
      } else if (e.key === 'Escape' && fullscreen) {
        setFullscreen(false);
      }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [payload.format, kind, slides.length, fullscreen]);

  const isSlides = payload.format === 'slides' || kind === 'ppt' || kind === 'ai_ppt';
  const isPdf = payload.format === 'pdf' || kind === 'pdf';
  const currentSlide = slides[slideIdx] || slides[0];

  return (
    <div className={`codex-viewer-shell ${fullscreen ? 'is-fullscreen' : ''}`}>
      <header className="codex-viewer-bar">
        <div className="codex-viewer-title">
          <span className="codex-seal-tag">
            {isSlides ? '幻灯放映' : isPdf ? '原卷阅览' : '书卷精读'}
          </span>
          <strong>{title}</strong>
          {filename && <small>（{filename}）</small>}
        </div>

        <Space wrap size={8}>
          {isSlides && (
            <Button size="small" onClick={() => setFullscreen((f) => !f)}>
              {fullscreen ? '退出全屏放映' : '全屏讲席放映 ⛶'}
            </Button>
          )}
          {isPdf && rawUrl && (
            <Button
              size="small"
              onClick={() => setPdfMode((m) => (m === 'embed' ? 'text' : 'embed'))}
            >
              {pdfMode === 'embed' ? '切换文字精排' : '切换原版PDF内嵌'}
            </Button>
          )}
          {downloadUrl && (
            <a href={downloadUrl} target="_blank" rel="noreferrer">
              <Button size="small">下载原文件 ↓</Button>
            </a>
          )}
          {onClose && (
            <Button size="small" onClick={onClose}>
              收起观看器 ✕
            </Button>
          )}
        </Space>
      </header>

      {/* 1. PPT / AI-PPT IN-PLACE SLIDE PRESENTER */}
      {isSlides && (
        <div className="codex-ppt-stage-layout">
          <aside className="codex-ppt-rail" aria-label="幻灯片目录">
            {slides.map((s, idx) => (
              <button
                key={s.index || idx}
                type="button"
                className={`codex-ppt-thumb ${idx === slideIdx ? 'active' : ''}`}
                onClick={() => setSlideIdx(idx)}
              >
                <span className="thumb-num">第 {idx + 1} 页</span>
                <span className="thumb-title">{s.title}</span>
              </button>
            ))}
          </aside>

          <div className="codex-ppt-canvas-wrap">
            {currentSlide ? (
              <article className="codex-ppt-slide">
                <div className="ppt-slide-ribbon">
                  <span>{title}</span>
                  <span>
                    卷页 {slideIdx + 1} / {slides.length}
                  </span>
                </div>

                <div className="ppt-slide-inner">
                  <h3 className="ppt-slide-heading">{currentSlide.title}</h3>
                  <ul className="ppt-slide-bullets">
                    {(currentSlide.bullets || []).map((b, bi) => (
                      <li key={bi}>{b.replace(/^◆\s*/, '')}</li>
                    ))}
                  </ul>

                  {currentSlide.task_prompt && (
                    <div className="ppt-slide-task-box">
                      <span className="ppt-task-seal">研习任务</span>
                      <p>{currentSlide.task_prompt}</p>
                    </div>
                  )}
                </div>

                {currentSlide.speaker_notes && (
                  <footer className="ppt-slide-notes">
                    <strong>讲授批注：</strong>
                    {currentSlide.speaker_notes}
                  </footer>
                )}
              </article>
            ) : (
              <div className="codex-empty-tip">暂无可放映的幻灯片页</div>
            )}

            <div className="codex-ppt-controls">
              <Button
                disabled={slideIdx <= 0}
                onClick={() => setSlideIdx((i) => Math.max(0, i - 1))}
              >
                ← 上一页
              </Button>
              <span className="ppt-page-indicator">
                第 <strong>{slideIdx + 1}</strong> / {slides.length || 1} 页（支持键盘 ← → 翻页）
              </span>
              <Button
                type="primary"
                disabled={slideIdx >= slides.length - 1}
                onClick={() => setSlideIdx((i) => Math.min(slides.length - 1, i + 1))}
              >
                下一页 →
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* 2. PDF IN-PLACE VIEWER (INLINE EMBED + EXTRACTED TEXT) */}
      {!isSlides && isPdf && (
        <div className="codex-pdf-viewer">
          {pdfMode === 'embed' && rawUrl ? (
            <iframe
              title={title}
              src={rawUrl}
              className="codex-pdf-iframe"
            />
          ) : (
            <div className="codex-doc-reader">
              {pages.map((pg) => (
                <section key={pg.index} className="codex-doc-page">
                  <div className="codex-page-tag">第 {pg.index} 页</div>
                  <pre className="codex-page-pre">{pg.text}</pre>
                </section>
              ))}
            </div>
          )}
        </div>
      )}

      {/* 3. WORD / TEXT IN-PLACE STRUCTURED READER */}
      {!isSlides && !isPdf && (
        <div className="codex-word-layout">
          {sections.length > 1 && (
            <aside className="codex-word-toc">
              <div className="toc-head">篇章目录</div>
              {sections.map((sec, idx) => (
                <button
                  key={idx}
                  type="button"
                  className={activeSec === idx ? 'active' : ''}
                  onClick={() => setActiveSec(idx)}
                >
                  {sec.heading}
                </button>
              ))}
            </aside>
          )}
          <div className="codex-doc-reader">
            {sections.map((sec, idx) => (
              <section
                key={idx}
                className={`codex-doc-section ${idx === activeSec ? 'highlighted' : ''}`}
              >
                <h4>{sec.heading}</h4>
                {sec.paragraphs.map((p, pi) => (
                  <p key={pi}>{p}</p>
                ))}
              </section>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
