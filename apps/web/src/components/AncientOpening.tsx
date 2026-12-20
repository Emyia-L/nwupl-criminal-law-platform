import { useEffect, useState } from 'react';
import CoiledXiezhiSvg from './CoiledXiezhiSvg';
import './ancient-opening.css';

export type OpeningStage = 'codex' | 'leaping' | 'finished';

export default function AncientOpening({
  playKey,
  onStageChange,
}: {
  playKey: number;
  onStageChange: (stage: OpeningStage) => void;
}) {
  const [stage, setStage] = useState<OpeningStage>('codex');

  useEffect(() => {
    setStage('codex');
    onStageChange('codex');

    const leapTimer = window.setTimeout(() => {
      setStage('leaping');
      onStageChange('leaping');
    }, 3050);

    const doneTimer = window.setTimeout(() => {
      setStage('finished');
      onStageChange('finished');
    }, 4550);

    return () => {
      window.clearTimeout(leapTimer);
      window.clearTimeout(doneTimer);
    };
  }, [playKey, onStageChange]);

  function skipOpening() {
    setStage('finished');
    onStageChange('finished');
  }

  if (stage === 'finished') return null;

  return (
    <div
      className={`codex-opening-overlay is-${stage}`}
      role="region"
      aria-label="古籍神兽獬豸与西法大精神全屏开场"
    >
      {/* Unfurling Ancient Pale-Yellow Paper Sheet that expands to cover the whole viewport */}
      <div className="codex-unfurl-sheet" aria-hidden="true" />

      {/* Skip control in corner */}
      <button type="button" className="codex-skip-btn" onClick={skipOpening}>
        跳过卷首开场 →
      </button>

      {/* Open Thread-Bound Ancient Codex Spread (古籍善本双页乌丝栏) */}
      <div className="codex-book-spread">
        {/* Thread-bound stitches on outer spine */}
        <div className="codex-thread-spine left" aria-hidden="true">
          <i /><i /><i /><i />
        </div>

        <div className="codex-double-frame">
          {/* LEFT FOLIO: Woodblock Xiezhi Illustration Page */}
          <div className="codex-folio folio-illustration">
            <div className="codex-folio-corner tl" />
            <div className="codex-folio-corner bl" />
            <span className="codex-woodblock-caption">古本刻绘 · 司直神兽獬豸图</span>

            {/* Placeholder shadow on page after Xiezhi leaps off */}
            <div className="codex-beast-cradle" aria-hidden="true" />
          </div>

          {/* CENTER BANXIN (版心鱼尾) */}
          <div className="codex-banxin" aria-hidden="true">
            <span className="codex-fishtail top">▼</span>
            <span className="codex-banxin-title">刑法智析 · 卷首</span>
            <span className="codex-fishtail mid">▲</span>
            <span className="codex-banxin-sub">西北政法大学</span>
            <span className="codex-banxin-leaf">壹</span>
          </div>

          {/* RIGHT FOLIO: Brush-Ink Calligraphy of NWUPL Spirit */}
          <div className="codex-folio folio-calligraphy">
            <div className="codex-folio-corner tr" />
            <div className="codex-folio-corner br" />

            <div className="codex-calligraphy-columns">
              <div className="codex-col col-heading">
                <img src="/nwupl-emblem.png" alt="西北政法大学校徽" className="codex-nwupl-emblem" />
                <span>西北政法大学</span>
              </div>

              <div className="codex-col col-motto">
                <strong>严谨 · 求实 · 文明 · 公正</strong>
              </div>

              <div className="codex-col col-prose">
                <span>老延安精神薪火相传　法安天下德润人心</span>
              </div>

              <div className="codex-col col-prose delay-1">
                <span>獬豸者一角神兽也　明辨曲直　触不直者去之</span>
              </div>

              <div className="codex-col col-prose delay-2">
                <span>明法笃行致公尽意　铸魂育人守正创新</span>
              </div>

              <div className="codex-col col-seal">
                <div className="codex-cinnabar-stamp" aria-label="西法大司直朱砂印">
                  <span>西法</span>
                  <span>司直</span>
                </div>
                <small>刑法分论典籍</small>
              </div>
            </div>
          </div>
        </div>

        <div className="codex-thread-spine right" aria-hidden="true">
          <i /><i /><i /><i />
        </div>
      </div>

      {/* LEAPING XIEZHI ACTOR:
          Holds on the left folio for 3s, then leaps across viewport to bottom-right,
          turning from black woodblock ink to Cinnabar Vermilion (丹朱红砂) and curling into Little Xiezhi! */}
      <div className={`codex-leaping-xiezhi is-${stage}`} aria-hidden="true">
        <img
          src="/xiezhi-woodblock-ink.png"
          alt=""
          className="xz-layer xz-ink-woodblock"
        />
        <img
          src="/xiezhi-woodblock-cinnabar.png"
          alt=""
          className="xz-layer xz-cinnabar-woodblock"
        />
        <div className="xz-layer xz-coiled-little">
          <CoiledXiezhiSvg size={64} />
        </div>
      </div>
    </div>
  );
}
