import { useEffect, useRef, useState, type ReactNode } from 'react';
import { query } from '../api/research';
import { useIdentity } from '../identity';
import CoiledXiezhiSvg from './CoiledXiezhiSvg';
import './assistant-bubble.css';

type Msg = { role: 'user' | 'assistant'; content: string };

const WELCOME_MSG: Msg = {
  role: 'assistant',
  content:
    '你好，我是古籍司直小神兽 **獬豸解惑**。\n\n我可以为你结构化辨析刑法概念、犯罪构成要件、易混淆罪名界分与典型法理。直接输入疑问或点选下方简签即可发问。',
};

const STARTERS = [
  '什么是犯罪构成要件？',
  '如何区分抢劫罪与敲诈勒索罪？',
  '正当防卫的成立条件有哪些？',
];

function renderInline(text: string): ReactNode[] {
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return tokens.map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={i}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return <code key={i} className="ab-inline-code">{part.slice(1, -1)}</code>;
    }
    return <span key={i}>{part}</span>;
  });
}

function FormattedMessage({ content }: { content: string }) {
  const lines = content.replace(/\r\n/g, '\n').split('\n');
  const blocks: ReactNode[] = [];
  let listType: 'ul' | 'ol' | null = null;
  let listItems: ReactNode[] = [];

  const flushList = (keySeed: number) => {
    if (!listType || !listItems.length) return;
    if (listType === 'ul') {
      blocks.push(<ul key={`ul-${keySeed}`} className="ab-md-list">{listItems}</ul>);
    } else {
      blocks.push(<ol key={`ol-${keySeed}`} className="ab-md-list ab-md-ol">{listItems}</ol>);
    }
    listType = null;
    listItems = [];
  };

  lines.forEach((rawLine, idx) => {
    const line = rawLine.trim();
    if (!line) {
      flushList(idx);
      return;
    }
    if (/^-{3,}$/.test(line)) {
      flushList(idx);
      blocks.push(<hr key={`hr-${idx}`} className="ab-md-hr" />);
      return;
    }
    const headingMatch = line.match(/^(#{1,4})\s+(.+)$/);
    if (headingMatch) {
      flushList(idx);
      blocks.push(
        <div key={`h-${idx}`} className="ab-md-heading">
          {renderInline(headingMatch[2])}
        </div>,
      );
      return;
    }
    const ulMatch = line.match(/^[-*•·]\s+(.+)$/);
    if (ulMatch) {
      if (listType && listType !== 'ul') flushList(idx);
      listType = 'ul';
      listItems.push(<li key={`li-${idx}`}>{renderInline(ulMatch[1])}</li>);
      return;
    }
    const olMatch = line.match(/^\d+[.、)]\s+(.+)$/);
    if (olMatch) {
      if (listType && listType !== 'ol') flushList(idx);
      listType = 'ol';
      listItems.push(<li key={`li-${idx}`}>{renderInline(olMatch[1])}</li>);
      return;
    }
    flushList(idx);
    blocks.push(
      <p key={`p-${idx}`} className="ab-md-p">
        {renderInline(line)}
      </p>,
    );
  });
  flushList(lines.length);

  return <div className="ab-md-root">{blocks}</div>;
}

export default function AssistantBubble({ hiddenDuringOpening = false }: { hiddenDuringOpening?: boolean }) {
  const { userId, identity, requireAuth } = useIdentity();
  const [open, setOpen] = useState(false);
  const [configured, setConfigured] = useState<boolean | null>(null);
  const [messages, setMessages] = useState<Msg[]>([WELCOME_MSG]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open || !userId || configured !== null) return;
    let active = true;
    query<{ configured: boolean }>(userId, '/assistant/status')
      .then((res) => {
        if (active) setConfigured(res.configured);
      })
      .catch(() => {
        if (active) setConfigured(false);
      });
    return () => {
      active = false;
    };
  }, [open, userId, configured]);

  useEffect(() => {
    if (open && listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [messages, open, busy]);

  function handleTriggerClick() {
    if (open) {
      setOpen(false);
      return;
    }
    if (!identity) {
      requireAuth('请先登录或注册账号，即可唤醒丹朱小獬豸为您解惑', () => setOpen(true));
      return;
    }
    setOpen(true);
  }

  async function send(text?: string) {
    const content = (text ?? input).trim();
    if (!content || busy) return;
    if (!userId) {
      requireAuth('请先登录或注册账号后再向小獬豸提问', () => {});
      return;
    }
    const history = messages.slice(1).slice(-6);
    const nextUser: Msg = { role: 'user', content };
    setMessages((prev) => [...prev, nextUser]);
    if (!text) setInput('');
    setBusy(true);
    try {
      const res = await query<{ reply: string; configured: boolean }>(userId, '/assistant/chat', {
        message: content,
        history,
      });
      setConfigured(res.configured);
      setMessages((prev) => [...prev, { role: 'assistant', content: res.reply }]);
    } catch (e) {
      const err = e instanceof Error ? e.message : '请求失败，请稍后重试。';
      setMessages((prev) => [...prev, { role: 'assistant', content: err }]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={'ab-wrapper' + (hiddenDuringOpening ? ' is-opening-hidden' : ' is-landed')}>
      {open && (
        <section className="ab-panel" aria-label="小獬豸AI解惑">
          <header className="ab-header">
            <div className="ab-header-brand">
              <span className="ab-orb">
                <CoiledXiezhiSvg size={38} />
              </span>
              <div>
                <div className="ab-header-title">
                  小獬豸解惑 <span className="ab-seal-mini">司直</span>
                </div>
                <div className="ab-header-sub">
                  <span className={'ab-dot' + (configured !== false ? ' online' : '')} />
                  {configured === false ? '待配置模型' : '丹朱神兽 · 刑法概念智析'}
                </div>
              </div>
            </div>
            <div className="ab-header-actions">
              <button
                type="button"
                className="ab-icon-btn"
                title="清空卷轴对话"
                onClick={() => setMessages([WELCOME_MSG])}
              >
                新卷
              </button>
              <button
                type="button"
                className="ab-icon-btn ab-close-btn"
                aria-label="收起小獬豸解惑窗口"
                onClick={() => setOpen(false)}
              >
                ✕
              </button>
            </div>
          </header>

          <div className="ab-messages" ref={listRef}>
            {messages.map((m, i) => (
              <div key={i} className={'ab-msg ' + m.role}>
                {m.role === 'assistant' ? (
                  <div className="ab-bubble-assistant">
                    <FormattedMessage content={m.content} />
                  </div>
                ) : (
                  <div className="ab-bubble-user">{m.content}</div>
                )}
              </div>
            ))}
            {busy && (
              <div className="ab-msg assistant">
                <div className="ab-bubble-assistant ab-thinking">
                  <span className="ab-pulse-dot" />
                  <span className="ab-pulse-dot" />
                  <span className="ab-pulse-dot" />
                </div>
              </div>
            )}
          </div>

          {messages.length <= 1 && (
            <div className="ab-starters">
              {STARTERS.map((q) => (
                <button key={q} type="button" className="ab-starter-chip" onClick={() => void send(q)}>
                  {q}
                </button>
              ))}
            </div>
          )}

          <form
            className="ab-composer"
            onSubmit={(e) => {
              e.preventDefault();
              void send();
            }}
          >
            <input
              className="ab-input"
              aria-label="向小獬豸输入刑法问题"
              placeholder="执笔发问刑法概念，按 Enter 呈递…"
              value={input}
              disabled={busy}
              onChange={(e) => setInput(e.target.value)}
            />
            <button
              type="submit"
              className="ab-send-btn"
              disabled={busy || !input.trim()}
              aria-label="发送提问"
            >
              问
            </button>
          </form>
        </section>
      )}

      <button
        type="button"
        className={'ab-xiezhi-trigger' + (open ? ' open' : '')}
        aria-label={open ? '收起小獬豸解惑' : '点开右下角丹朱小獬豸获取AI解惑'}
        title="点开丹朱小獬豸 · AI解惑"
        onClick={handleTriggerClick}
      >
        <span className="ab-xiezhi-slip" aria-hidden="true">
          {open ? '收起书卷' : '獬豸解惑'}
        </span>
        <span className="ab-xiezhi-medallion">
          <CoiledXiezhiSvg size={62} />
        </span>
      </button>
    </div>
  );
}
