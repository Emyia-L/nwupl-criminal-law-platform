"""Clean OCR noise, reflow broken Chinese line breaks, and group source spans into readable bubbles."""
from __future__ import annotations

import re

CN_CHAR = r'[\u4e00-\u9fff]'
SENTENCE_END = ('。', '！', '？', '：', '；', '”', '）', '】', '》', '…', '.', '!', '?', ';', ':')
NEW_PARA_RE = re.compile(
    r'^(?:'
    r'第[一二三四五六七八九十百零〇\d]+[编章节条款项]'
    r'|[一二三四五六七八九十]+、'
    r'|（[一二三四五六七八九十\d]+）'
    r'|\([一二三四五六七八九十\d]+\)'
    r'|\d{1,2}[\.、．]\s*'
    r'|【[^】]+】'
    r'|★'
    r'|(?:立法依据|规范条文|法条原文|保护法益|犯罪主体|犯罪客体|客观方面|主观方面|构成要件|法定刑|量刑标准|司法适用|罪名区分|证据审查|案情简介|基本案情|裁判要点|裁判理由|指导意义|典型意义|关联罪名|要点提示|本罪)[：:]'
    r')'
)
RUNNING_HEADER_RE = re.compile(
    r'^(?:'
    r'\d{1,4}\s*[;；:·\s]*第\s*[一二三四五六七八九十百\d\s]+\s*[编章节].*$'
    r'|第\s*[一二三四五六七八九十百\d\s]+\s*[编章节].*\d{1,4}$'
    r'|/\d{1,3}$'
    r'|\d{1,4}$'
    r'|第\s*[·ˉ\-—]?\s*\d{1,3}\s*条$'
    r'|[·ˉ\-—]+$'
    r'|第二编\s*分\s*则$'
    r'|第一编\s*总\s*则$'
    r')'
)


def _is_ocr_garble_line(line: str) -> bool:
    s = line.strip()
    if not s:
        return True
    if RUNNING_HEADER_RE.match(s):
        return True
    if len(s) <= 2 and not re.search(CN_CHAR, s):
        return True
    # Detect lines with heavy random OCR noise (e.g. "笆＿芍 -f} 尹）工l 歹-(1 f l 3")
    cn = len(re.findall(CN_CHAR, s))
    junk = len(re.findall(r'[\{\}\[\]\|\\~`^_ˉ＿\-\+=\*\/<>]', s))
    latin = len(re.findall(r'[A-Za-z]', s))
    if len(s) >= 6 and junk >= 3 and cn < len(s) * 0.45:
        return True
    if len(s) >= 8 and (junk + latin) > cn * 1.5 and not re.search(r'https?://', s):
        return True
    return False


def _clean_inline_ocr(text: str) -> str:
    # Remove stray OCR footnote markers like 〔6:〕 or 〔150〕
    text = re.sub(r'〔\s*[\d:;：]{1,5}\s*〕', '', text)
    # Remove stray spaces between Chinese characters (e.g., "为 宗 旨" -> "为宗旨", "分  则" -> "分则")
    for _ in range(3):
        text = re.sub(rf'({CN_CHAR})[ \t]+({CN_CHAR})', r'\1\2', text)
    # Remove stray spaces before Chinese punctuation
    text = re.sub(r'[ \t]+([，。；：！？、）】》」』])', r'\1', text)
    text = re.sub(r'([（【《「『])[ \t]+', r'\1', text)
    # Collapse multiple spaces
    text = re.sub(r'[ \t]{2,}', ' ', text)
    return text.strip()


def reflow_text(raw: str) -> list[str]:
    """Clean OCR noise and join mid-sentence hard line breaks into clean paragraphs."""
    lines = [l.strip() for l in raw.replace('\r\n', '\n').replace('\r', '\n').split('\n')]
    cleaned = [_clean_inline_ocr(l) for l in lines if not _is_ocr_garble_line(l)]
    cleaned = [l for l in cleaned if l]
    if not cleaned:
        return []

    paragraphs: list[str] = []
    buf = ''
    for line in cleaned:
        if not buf:
            buf = line
            continue
        # Start a new paragraph if previous ended with terminal punctuation and next starts a new marker,
        # or if next line clearly starts a new numbered/titled block.
        if NEW_PARA_RE.match(line):
            paragraphs.append(buf)
            buf = line
        elif buf.endswith(SENTENCE_END) and len(buf) >= 24:
            paragraphs.append(buf)
            buf = line
        else:
            # Join mid-sentence line break seamlessly
            if re.search(rf'{CN_CHAR}$', buf) and re.match(rf'^{CN_CHAR}', line):
                buf += line
            elif buf.endswith(('，', '、', '（', '【', '“', '《')):
                buf += line
            else:
                buf += line if re.search(CN_CHAR, buf[-1:]) or re.search(CN_CHAR, line[:1]) else ' ' + line
    if buf:
        paragraphs.append(buf)
    return paragraphs


def build_lecture_bubbles(blocks: list[dict], crime_name: str) -> list[dict]:
    """Group Word lecture blocks into semantic section bubbles (no raw paragraph numbers)."""
    bubbles: list[dict] = []
    cur_title = '基本概览与规范依据'
    cur_paras: list[str] = []
    cur_urls: list[str] = []

    def flush():
        nonlocal cur_paras, cur_urls
        if cur_paras:
            bubbles.append(dict(title=cur_title, paragraphs=cur_paras, urls=list(dict.fromkeys(cur_urls))))
            cur_paras = []
            cur_urls = []

    for idx, b in enumerate(blocks):
        text = b['span'].text.strip()
        urls = list(getattr(b['span'], 'urls', []) or [])
        if not text:
            continue
        # Skip the duplicate top crime heading itself (already shown in the card title)
        if idx == 0 and b['heading'] in (2, 3) and crime_name.rstrip('罪') in text:
            continue
        if b['heading'] in (1, 2, 3, 4):
            flush()
            cur_title = _clean_inline_ocr(re.sub(r'^\d{1,2}\s+', '', text))
        else:
            # Clean any accidental line breaks inside Word paragraphs too
            paras = reflow_text(text)
            cur_paras.extend(paras)
            cur_urls.extend(urls)
    flush()
    return bubbles


def build_slides_bubbles(blocks: list[dict]) -> list[dict]:
    """Clean PPT slides: drop cover slides, extract slide headings, fix broken newlines, merge by heading."""
    bubbles: list[dict] = []
    cur_title = '核心要点'
    cur_paras: list[str] = []

    def flush():
        nonlocal cur_paras
        if cur_paras:
            bubbles.append(dict(title=cur_title, paragraphs=cur_paras, urls=[]))
            cur_paras = []

    slide_heading_re = re.compile(r'^[一二三四五六七八九十]+、.{2,35}$')
    for b in blocks:
        raw = b['span'].text.strip()
        if not raw:
            continue
        lines = [l.strip() for l in raw.splitlines() if l.strip()]
        # Detect cover-only slide (e.g., "第二节 / 背叛国家罪 / /17 / 第十七章 / 危害国家安全罪")
        non_meta = [
            l for l in lines
            if not re.match(r'^(?:第[一二三四五六七八九十百\d]+[章节]|/\d+|\d+)$', re.sub(r'\s+', '', l))
        ]
        if len(non_meta) <= 2 and sum(len(x) for x in non_meta) <= 35:
            continue

        # In these PPTs, the section heading (e.g. "一、背叛国家罪的概念与构成特征") often sits at the last line!
        detected_heading = None
        body_lines = []
        for l in lines:
            cl = _clean_inline_ocr(l)
            if not cl or _is_ocr_garble_line(cl):
                continue
            if re.match(r'^第[一二三四五六七八九十百\d]+章', cl) and len(cl) < 25:
                continue
            if slide_heading_re.match(cl) and '。' not in cl:
                detected_heading = cl
            else:
                body_lines.append(cl)

        # Fix broken single-char lines like "1." / "本" / "罪侵犯的客体"
        joined = '\n'.join(body_lines)
        joined = re.sub(r'(\d+[\.、])\s*\n\s*', r'\1 ', joined)
        joined = re.sub(r'([（(][一二三四五六七八九十\d]+[）)])\s*\n\s*', r'\1', joined)
        paras = reflow_text(joined)
        if not paras:
            continue

        if detected_heading and detected_heading != cur_title:
            flush()
            cur_title = detected_heading
        cur_paras.extend(paras)

    flush()
    return bubbles


def build_textbook_bubbles(blocks: list[dict], crime_name: str) -> list[dict]:
    """Join textbook pages, trim to the target crime section, clean OCR noise, and split into bubbles."""
    full_raw = '\n'.join(b['span'].text for b in blocks if b['span'].text.strip())
    # Try to trim before this crime's section header (e.g., "第二节 背叛国家罪")
    core = crime_name.rstrip('罪')
    if len(core) >= 2:
        m_start = re.search(rf'第[一二三四五六七八九十百]+节\s*[^\n]{{0,6}}{re.escape(core)}', full_raw)
        if m_start:
            full_raw = full_raw[m_start.start():]
        # Trim at the start of the NEXT section (after at least 200 chars)
        m_next = re.search(r'\n第[一二三四五六七八九十百]+节\s*[^\n]{2,30}', full_raw[200:])
        if m_next:
            full_raw = full_raw[:200 + m_next.start()]

    paras = reflow_text(full_raw)
    if not paras:
        return []

    bubbles: list[dict] = []
    cur_title = '理论阐释'
    cur_paras: list[str] = []
    major_re = re.compile(r'^[一二三四五六七八九十]+、.{2,36}$')

    for p in paras:
        # Skip the bare "第X节 XXX罪" line
        if re.match(r'^第[一二三四五六七八九十百]+节', p) and len(p) < 35:
            continue
        if major_re.match(p) and '。' not in p:
            if cur_paras:
                bubbles.append(dict(title=cur_title, paragraphs=cur_paras, urls=[]))
                cur_paras = []
            cur_title = p
        else:
            cur_paras.append(p)
    if cur_paras:
        bubbles.append(dict(title=cur_title, paragraphs=cur_paras, urls=[]))
    return bubbles


CN_ART_PREFIX = re.compile(r'第[一二三四五六七八九十百零〇]+条(?:之[一二三四五六七八九十]+)?\s*(?:〔[^〕]{1,8}〕)?\s*【[^】]+】')


def build_statute_bubbles(blocks: list[dict], article_label: str, statute_title: str) -> tuple[str, list[dict]]:
    """Slice exact Criminal Law article from 《刑法一本通》, clean OCR noise, return (pure_statute, bubbles)."""
    full_raw = '\n'.join(b['span'].text for b in blocks if b['span'].text.strip())
    # Locate the target article's 【statute_title】
    anchor = f'【{statute_title}】'
    pos = full_raw.find(anchor)
    if pos != -1:
        # Back up to the "第...条" right before 【...】
        line_start = full_raw.rfind('\n', 0, pos)
        start = line_start + 1 if line_start != -1 else 0
        # Find the next Criminal Law article after start + len(anchor)
        m_next = CN_ART_PREFIX.search(full_raw, pos + len(anchor))
        sliced = full_raw[start:m_next.start()] if m_next else full_raw[start:]
    else:
        sliced = full_raw

    paras = reflow_text(sliced)
    if not paras:
        return '', []

    # First 1-2 paragraphs before any judicial interpretation/amendment are the pure statutory text
    statute_paras: list[str] = []
    interp_paras: list[str] = []
    in_interp = False
    for i, p in enumerate(paras):
        if i > 0 and (
            p.startswith(('★', '【司法解释', '【相关规定', '【立法解释', '【关联', '【指导', '最高人民', '199', '200', '201', '202'))
            or '立案追诉标准' in p
            or '修正案' in p
            or '《' in p[:15]
        ):
            in_interp = True
        if in_interp:
            interp_paras.append(p)
        else:
            statute_paras.append(p)

    pure_statute = '\n'.join(statute_paras)
    bubbles = [dict(title=f'{article_label} · 法条原文', paragraphs=statute_paras, urls=[])]
    if interp_paras:
        bubbles.append(dict(title=f'{article_label} · 司法解释与适用指引', paragraphs=interp_paras, urls=[]))
    return pure_statute, bubbles


def build_case_bubbles(blocks: list[dict], case_title: str) -> list[dict]:
    """Group a case's Word blocks into clean semantic bubbles."""
    bubbles: list[dict] = []
    cur_title = '案例正文'
    cur_paras: list[str] = []
    cur_urls: list[str] = []

    def flush():
        nonlocal cur_paras, cur_urls
        if cur_paras:
            bubbles.append(dict(title=cur_title, paragraphs=cur_paras, urls=list(dict.fromkeys(cur_urls))))
            cur_paras = []
            cur_urls = []

    for idx, b in enumerate(blocks):
        text = b['span'].text.strip()
        urls = list(getattr(b['span'], 'urls', []) or [])
        if not text:
            continue
        if idx == 0 and b['heading'] in (1, 2, 3) and (case_title[:8] in text or text in case_title):
            continue
        if b['heading'] in (1, 2, 3, 4):
            flush()
            cur_title = _clean_inline_ocr(text)
        else:
            cur_paras.extend(reflow_text(text))
            cur_urls.extend(urls)
    flush()
    return bubbles
