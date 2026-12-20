"""Compile all supplied teaching materials (11 Word lecture notes, 11 PPT decks,
《刑法学》下册各论 textbook, and 《刑法一本通》) into a structured chapter & crime curriculum.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
from pathlib import Path
from docx import Document
from docx.table import Table

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'content/courses/material-reading.json'

CHAPTERS = [
    (1, 16, '刑法各论概述', '第一 '),
    (2, 17, '危害国家安全罪', '第二 '),
    (3, 18, '危害公共安全罪', '第三 '),
    (4, 19, '破坏社会主义市场经济秩序罪', '第四 '),
    (5, 20, '侵犯公民人身权利、民主权利罪', '第五 '),
    (6, 21, '侵犯财产罪', '第六 '),
    (7, 22, '妨害社会管理秩序罪', '第七 '),
    (8, 23, '危害国防利益罪', '第八 '),
    (9, 24, '贪污贿赂罪', '第九 '),
    (10, 25, '渎职罪', '第十 '),
    (11, 26, '军人违反职责罪', '第十一 '),
]

CN_NUM = {'零': 0, '〇': 0, '一': 1, '二': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}


def cn_to_int(s: str) -> int:
    if not s:
        return 0
    if s.isdigit():
        return int(s)
    total, cur = 0, 0
    for ch in s:
        if ch == '百':
            total += (cur or 1) * 100
            cur = 0
        elif ch == '十':
            total += (cur or 1) * 10
            cur = 0
        elif ch in CN_NUM:
            cur = CN_NUM[ch]
    return total + cur


def norm(s: str) -> str:
    return re.sub(r'[^\u4e00-\u9fff0-9]', '', s)


def clean_heading(text: str) -> str:
    s = re.sub(r'\s+', ' ', text).strip()
    s = re.sub(r'^(?:第[一二三四五六七八九十百]+章|\d{1,2})\s+', '', s).strip()
    return s


def strip_article_parens(title: str) -> str:
    base = re.split(r'[（(]', title, maxsplit=1)[0].strip()
    base = re.sub(r'^(?:第[一二三四五六七八九十百]+章|\d{1,2}|[一二三四五六七八九十]+、)\s*', '', base).strip()
    return base


def extract_articles(text: str) -> list[str]:
    """Extract Criminal Law article keys like '264', '276-1', '133-2' from a heading or text."""
    found: list[str] = []
    # Match patterns like 第264条, 第276条之一, 第133条之二, 第140—150条 (only single/listed articles, not wide ranges)
    for m in re.finditer(r'第(\d{3})条(?:之([一二三四五六七八九十\d]+))?', text):
        num = int(m.group(1))
        if 102 <= num <= 451:
            sub = cn_to_int(m.group(2)) if m.group(2) else 0
            key = f'{num}' + (f'-{sub}' if sub else '')
            if key not in found:
                found.append(key)
    return found


def format_article_label(keys: list[str]) -> str:
    if not keys:
        return ''
    sub_cn = {1: '之一', 2: '之二', 3: '之三', 4: '之四'}
    parts = []
    for k in keys:
        if '-' in k:
            n, s = k.split('-', 1)
            parts.append(f'第{n}条{sub_cn.get(int(s), "之" + s)}')
        else:
            parts.append(f'第{k}条')
    return '刑法' + '、'.join(parts)


def make_id(prefix: str, seed: str) -> str:
    return f'{prefix}.{hashlib.sha256(seed.encode("utf8")).hexdigest()[:16]}'


def index_yibentong(ybt_source: dict) -> tuple[dict[str, tuple[int, int, str]], dict[str, str]]:
    """Index Criminal Law special-part articles (102..451) in 《刑法一本通》."""
    pattern = re.compile(
        r'第([一二三四五六七八九十百零〇]+)条(?:之([一二三四五六七八九十]+))?'
        r'(?:\s*[〔\[\(][^〕\]\)\n]{1,12}[〕\]\)])?\s*【([^】\n]{1,60})】'
    )
    markers = []
    for i, sp in enumerate(ybt_source['spans']):
        if i < 50:
            continue
        for m in pattern.finditer(sp['text']):
            num = cn_to_int(m.group(1))
            if 102 <= num <= 451:
                sub = cn_to_int(m.group(2)) if m.group(2) else 0
                key = f'{num}' + (f'-{sub}' if sub else '')
                markers.append((i, key, m.group(3).strip()))
    ordered = []
    seen = set()
    for idx, key, title in markers:
        if key not in seen:
            seen.add(key)
            ordered.append((idx, key, title))
    art_ranges: dict[str, tuple[int, int, str]] = {}
    name_to_key: dict[str, str] = {}
    for pos, (start, key, title) in enumerate(ordered):
        end = ordered[pos + 1][0] if pos + 1 < len(ordered) else len(ybt_source['spans'])
        # Include the page where next article starts only if same page, else stop before next page
        if end <= start:
            end = start + 1
        end = min(end, start + 10)
        art_ranges[key] = (start, end, title)
        name_to_key[norm(title)] = key
    return art_ranges, name_to_key


def index_textbook(tb_source: dict, ppt_sections_all: list[tuple[int, int, str]]) -> dict[tuple[int, int], tuple[int, int]]:
    """Align all 127 PPT sections sequentially to 《刑法学》下册各论 PDF pages."""
    spans = tb_source['spans']
    hits: list[int | None] = []
    cursor = 16
    for ch, sec_num, title in ppt_sections_all:
        target = norm(title)
        best_i = None
        for window in (cursor + 25, len(spans)):
            for i in range(cursor, min(window, len(spans))):
                lines = [re.sub(r'\s+', '', l) for l in spans[i]['text'].splitlines()]
                for l in lines:
                    m = re.match(r'^第([一二三四五六七八九十百]+)节(.+)$', l)
                    if m and cn_to_int(m.group(1)) == sec_num:
                        cand = norm(m.group(2))
                        common = sum(1 for c in set(target) if c in cand)
                        if common >= max(2, int(len(set(target)) * 0.55)):
                            best_i = i
                            break
                if best_i is not None:
                    break
            if best_i is not None:
                break
        if best_i is not None:
            cursor = best_i
        hits.append(best_i)

    # Second pass: recover any OCR-glitched section heading between its neighbors
    for idx, h in enumerate(hits):
        if h is not None:
            continue
        lo = next((hits[j] for j in range(idx - 1, -1, -1) if hits[j] is not None), 16)
        hi = next((hits[j] for j in range(idx + 1, len(hits)) if hits[j] is not None), len(spans))
        target = norm(ppt_sections_all[idx][2])
        best_i = None
        for i in range(lo, hi):
            text_n = norm(spans[i]['text'][:300])
            if target in text_n:
                best_i = i
                break
        if best_i is None and lo < hi:
            best_i = lo + 1 if lo + 1 < hi else lo
        hits[idx] = best_i

    ranges: dict[tuple[int, int], tuple[int, int]] = {}
    for idx, (ch, sec_num, _title) in enumerate(ppt_sections_all):
        start = hits[idx]
        if start is None:
            continue
        next_start = next((hits[j] for j in range(idx + 1, len(hits)) if hits[j] is not None and hits[j] > start), len(spans))
        end = min(next_start, start + 15)
        if end <= start:
            end = min(start + 1, len(spans))
        ranges[(ch, sec_num)] = (start, end)
    return ranges


def names_match(a: str, b: str) -> bool:
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    # Handle slight wording differences like 生产销售假药罪 vs 生产销售提供假药罪
    if (na in nb or nb in na) and min(len(na), len(nb)) >= 3:
        return True
    # Handle multi-crime headings containing the target crime
    parts_a = [norm(x) for x in re.split(r'[、；;，,/]', a) if norm(x)]
    if nb in parts_a:
        return True
    return False


def classify_part(h1_title: str) -> str:
    if '第一篇' in h1_title:
        return 'doctrine'
    if '第二篇' in h1_title:
        return 'crimes'
    if '第三篇' in h1_title:
        return 'practice'
    if '第四篇' in h1_title:
        return 'norms'
    if '第五篇' in h1_title:
        return 'cases'
    if '第六篇' in h1_title:
        return 'index'
    if '目录' in h1_title or '编制说明' in h1_title or '使用说明' in h1_title:
        return 'guide'
    return 'other'


def source_category(filename: str) -> str:
    low = filename.lower()
    if low.endswith('.docx'):
        return 'lecture'
    if low.endswith('.pptx'):
        return 'slides'
    if '刑法一本通' in filename:
        return 'statutes'
    return 'textbook'


def main():
    manifest = json.loads((ROOT / 'var/刑法资料提取/清单.json').read_text('utf8'))
    with gzip.open(ROOT / 'content/materials/verified-library.jsonl.gz', 'rt', encoding='utf8') as stream:
        sources = {s['filename']: s for s in map(json.loads, stream)}

    tb_source = next(v for k, v in sources.items() if '下册各论' in k)
    ybt_source = next(v for k, v in sources.items() if '刑法一本通' in k)

    # Pre-scan all PPT sections so we can align textbook across all 11 chapters sequentially
    ppt_by_chapter: dict[int, tuple[dict, list[tuple[int, int, str, int, int]]]] = {}
    ppt_sections_all: list[tuple[int, int, str]] = []
    for number, ppt_num, _title, _prefix in CHAPTERS:
        ppt_name = next(k for k in sources if k.startswith(f'第{ppt_num}章 '))
        ppt_src = sources[ppt_name]
        starts: list[tuple[int, int, str]] = []
        sec_num = 0
        for i, sp in enumerate(ppt_src['spans']):
            compact = re.sub(r'\s+', '', sp['text'])
            m = re.match(r'^第([一二三四五六七八九十百]+)节(.+?)(?:/|[0-9]+第|$)', compact)
            if m:
                sec_num += 1
                starts.append((i, sec_num, m.group(2)))
                ppt_sections_all.append((number, sec_num, m.group(2)))
        entries = []
        for idx, (st, snum, sname) in enumerate(starts):
            en = starts[idx + 1][0] if idx + 1 < len(starts) else len(ppt_src['spans'])
            entries.append((snum, st, sname, st, en))
        ppt_by_chapter[number] = (ppt_src, entries)

    tb_ranges = index_textbook(tb_source, ppt_sections_all)
    ybt_ranges, ybt_name_to_key = index_yibentong(ybt_source)

    chapters = []
    total_crimes = 0
    total_blocks = 0

    for number, _ppt_num, ch_title, prefix in CHAPTERS:
        record = next(r for r in manifest if Path(r['file']).name.startswith(prefix))
        source = sources[Path(record['file']).name]
        doc = Document(record['file'])
        span_map = {s['locator'].split(' · ')[0]: s['id'] for s in source['spans']}
        paragraphs = {p._p: i for i, p in enumerate(doc.paragraphs, 1)}
        tables = {t._tbl: i for i, t in enumerate(doc.tables, 1)}

        # 1. Extract all Word blocks in exact document order
        blocks: list[dict] = []
        for block in doc.iter_inner_content():
            if isinstance(block, Table):
                for row_index, _row in enumerate(block.rows, 1):
                    key = f'表{tables[block._tbl]}第{row_index}行'
                    if key in span_map:
                        blocks.append(dict(span_id=span_map[key], source=source['ref'], heading=0, title=''))
            elif block.text.strip():
                key = f'正文第{paragraphs[block._p]}段'
                level = int(block.style.name[-1]) if re.fullmatch('Heading [1-9]', block.style.name) else 0
                if key not in span_map:
                    raise ValueError(key)
                blocks.append(dict(span_id=span_map[key], source=source['ref'], heading=level, title=block.text.strip() if level else ''))

        if {b['span_id'] for b in blocks} != {s['id'] for s in source['spans']}:
            raise ValueError('Incomplete document ' + ch_title)

        word_end = len(blocks)

        # Helper to append external source spans once per chapter and return [start, end]
        def append_spans(ext_src: dict, start_idx: int, end_idx: int) -> list[int]:
            st = len(blocks)
            for sp in ext_src['spans'][start_idx:end_idx]:
                blocks.append(dict(span_id=sp['id'], source=ext_src['ref'], heading=0, title=''))
            return [st, len(blocks)]

        # 2. Parse Heading 1 parts in Word doc
        h1_indices = [i for i in range(word_end) if blocks[i]['heading'] == 1]
        part_ranges: list[tuple[str, str, int, int]] = []
        for idx, start in enumerate(h1_indices):
            end = h1_indices[idx + 1] if idx + 1 < len(h1_indices) else word_end
            h1_text = blocks[start]['title']
            part_ranges.append((classify_part(h1_text), h1_text, start, end))

        # 3. Build chapter-level sections (Part 1, Part 3, Part 4, Part 5, Part 6, etc.)
        sections = []
        practice_items: list[dict] = []
        case_items: list[dict] = []
        p2_range: tuple[int, int] | None = None
        span_text_by_id = {s['id']: s['text'] for s in source['spans']}

        for kind, h1_text, start, end in part_ranges:
            if kind == 'crimes' and number != 1:
                p2_range = (start, end)
                continue
            if kind == 'guide' or '核验说明' in h1_text or '知识库建设规范' in h1_text:
                # Skip editorial/meta notes (编制说明, 目录, 使用说明, 核验说明) from student chapter menu
                continue
            sub_h2 = [i for i in range(start + 1, end) if blocks[i]['heading'] == 2]
            items = []
            for j, s_idx in enumerate(sub_h2):
                s_end = sub_h2[j + 1] if j + 1 < len(sub_h2) else end
                it_title = clean_heading(blocks[s_idx]['title'])
                item = dict(
                    id=make_id('sec', f'{number}:{blocks[s_idx]["span_id"]}'),
                    title=it_title,
                    range=[s_idx, s_end],
                )
                items.append(item)
                if kind == 'practice':
                    practice_items.append(item)
                elif kind == 'cases':
                    if not any(skip in it_title for skip in ('权威层级', '选取原则', '选取说明', '司法解释与规范')):
                        body_preview = ' '.join(span_text_by_id.get(blocks[k]['span_id'], '') for k in range(s_idx, min(s_end, s_idx + 12)))
                        case_items.append(dict(
                            id=make_id('case', f'{number}:{blocks[s_idx]["span_id"]}'),
                            title=it_title,
                            chapter_id=f'chapter.{number}',
                            chapter_number=number,
                            chapter_title=ch_title,
                            range=[s_idx, s_end],
                            preview=body_preview,
                        ))
            sec_obj = dict(
                id=make_id('part', f'{number}:{blocks[start]["span_id"]}'),
                title=clean_heading(h1_text),
                kind=kind,
                range=[start, end],
                items=items,
            )
            sections.append(sec_obj)

        # 4. Append all PPT slides for this chapter
        ppt_src, ppt_entries = ppt_by_chapter[number]
        ppt_offset = len(blocks)
        for sp in ppt_src['spans']:
            blocks.append(dict(span_id=sp['id'], source=ppt_src['ref'], heading=0, title=''))

        # Separate PPT overview sections vs PPT crime sections
        ppt_overview_ranges = []
        ppt_crime_entries = []
        for snum, _st, sname, rel_st, rel_en in ppt_entries:
            tb_r = tb_ranges.get((number, snum))
            tb_block_range = append_spans(tb_source, tb_r[0], tb_r[1]) if tb_r else None
            if number == 1 or '概述' in sname:
                ppt_overview_ranges.append(dict(
                    id=make_id('ov', f'{number}:ppt:{snum}'),
                    title=sname,
                    slides=[ppt_offset + rel_st, ppt_offset + rel_en],
                    textbook=tb_block_range,
                ))
            else:
                ppt_crime_entries.append(dict(
                    sec_num=snum,
                    name=sname,
                    slides=[ppt_offset + rel_st, ppt_offset + rel_en],
                    textbook=tb_block_range,
                    matched=False,
                ))

        # Attach overview modules as a clean chapter overview section
        if ppt_overview_ranges:
            overview_items = []
            for ov in ppt_overview_ranges:
                overview_items.append(dict(
                    id=ov['id'],
                    title=ov['title'] + ' · 要点精讲',
                    range=ov['slides'],
                ))
                if ov['textbook']:
                    overview_items.append(dict(
                        id=ov['id'] + '.tb',
                        title=ov['title'] + ' · 理论阐释',
                        range=ov['textbook'],
                    ))
            sections.insert(0, dict(
                id=make_id('part', f'{number}:overview'),
                title='本章导学与核心概览',
                kind='overview',
                range=ppt_overview_ranges[0]['slides'],
                items=overview_items,
            ))

        # 5. Parse Part 2 (逐罪研究) into clean crime groups & crime topics
        crime_groups: list[dict] = []
        if p2_range is not None:
            p2_start, p2_end = p2_range
            h2_in_p2 = [i for i in range(p2_start + 1, p2_end) if blocks[i]['heading'] == 2]

            # Detect whether crimes live at H2 (Ch2, Ch3, Ch6) or H3 (Ch4, Ch5, Ch7..11)
            h3_in_p2 = [i for i in range(p2_start + 1, p2_end) if blocks[i]['heading'] == 3]
            h3_crime_like = sum(1 for i in h3_in_p2 if '罪' in blocks[i]['title'] and ('（' in blocks[i]['title'] or '(' in blocks[i]['title']))
            crimes_at_h2 = h3_crime_like < 3 and number not in (4, 7)

            def build_crime_entry(full_title: str, lec_range: list[int] | None, seed: str) -> dict:
                cleaned = clean_heading(full_title)
                cname = strip_article_parens(cleaned)
                articles = extract_articles(cleaned)
                # Try matching a PPT entry
                matched_ppt = None
                for pe in ppt_crime_entries:
                    if not pe['matched'] and (names_match(cname, pe['name']) or names_match(cleaned, pe['name'])):
                        pe['matched'] = True
                        matched_ppt = pe
                        break
                # If no article numbers in heading, try lookup in 刑法一本通 by crime name
                if not articles:
                    k = ybt_name_to_key.get(norm(cname))
                    if k:
                        articles = [k]
                # Attach 刑法一本通 statute ranges
                statute_ranges = []
                for art_key in articles[:4]:
                    if art_key in ybt_ranges:
                        ys, ye, ytitle = ybt_ranges[art_key]
                        statute_ranges.append(dict(
                            article=format_article_label([art_key]),
                            title=ytitle,
                            range=append_spans(ybt_source, ys, ye),
                        ))
                # Cross-link related practice issues & cases in same chapter
                short_tokens = [t for t in re.split(r'[、；;，,/]', cname) if len(t) >= 2]
                rel_practice = [
                    dict(id=it['id'], title=it['title'])
                    for it in practice_items
                    if any(tok.rstrip('罪') in it['title'] and len(tok.rstrip('罪')) >= 2 for tok in short_tokens)
                ][:6]
                rel_cases = [
                    dict(id=it['id'], title=it['title'], chapter_id=it['chapter_id'], chapter_number=it['chapter_number'])
                    for it in case_items
                    if any(
                        (tok in it['title'] or tok in it['preview'])
                        and len(tok.rstrip('罪')) >= 2
                        for tok in short_tokens
                    )
                ][:8]
                return dict(
                    id=make_id('crime', f'{number}:{seed}'),
                    name=cname,
                    full_title=cleaned,
                    articles=articles,
                    article_label=format_article_label(articles),
                    has_lecture=lec_range is not None,
                    has_slides=matched_ppt is not None,
                    has_textbook=bool(matched_ppt and matched_ppt['textbook']),
                    has_statutes=bool(statute_ranges),
                    lecture=lec_range,
                    slides=matched_ppt['slides'] if matched_ppt else None,
                    textbook=matched_ppt['textbook'] if matched_ppt else None,
                    statutes=statute_ranges,
                    related_practice=rel_practice,
                    related_cases=rel_cases,
                )

            if crimes_at_h2:
                crimes = []
                for j, h2_i in enumerate(h2_in_p2):
                    h2_end = h2_in_p2[j + 1] if j + 1 < len(h2_in_p2) else p2_end
                    crimes.append(build_crime_entry(blocks[h2_i]['title'], [h2_i, h2_end], blocks[h2_i]['span_id']))
                crime_groups.append(dict(
                    id=make_id('grp', f'{number}:all'),
                    title=f'{ch_title} · 逐罪精讲',
                    crimes=crimes,
                ))
            else:
                for j, h2_i in enumerate(h2_in_p2):
                    h2_end = h2_in_p2[j + 1] if j + 1 < len(h2_in_p2) else p2_end
                    h2_title = clean_heading(blocks[h2_i]['title'])
                    h3_list = [k for k in range(h2_i + 1, h2_end) if blocks[k]['heading'] == 3]
                    # Special case: Ch7 "九节犯罪目录" is a directory overview, put it into sections!
                    if '目录' in h2_title and number == 7:
                        dir_items = []
                        for m_idx, h3_i in enumerate(h3_list):
                            h3_end = h3_list[m_idx + 1] if m_idx + 1 < len(h3_list) else h2_end
                            dir_items.append(dict(
                                id=make_id('sec', f'{number}:{blocks[h3_i]["span_id"]}'),
                                title=clean_heading(blocks[h3_i]['title']),
                                range=[h3_i, h3_end],
                            ))
                        sections.insert(1, dict(
                            id=make_id('part', f'{number}:dir'),
                            title='九节罪名全览目录',
                            kind='doctrine',
                            range=[h2_i, h2_end],
                            items=dir_items,
                        ))
                        continue
                    if not h3_list:
                        # Group itself is a single special rule/crime (e.g. Ch24 第394条)
                        crime_groups.append(dict(
                            id=make_id('grp', f'{number}:{blocks[h2_i]["span_id"]}'),
                            title=h2_title,
                            crimes=[build_crime_entry(h2_title, [h2_i, h2_end], blocks[h2_i]['span_id'])],
                        ))
                    else:
                        crimes = []
                        for m_idx, h3_i in enumerate(h3_list):
                            h3_end = h3_list[m_idx + 1] if m_idx + 1 < len(h3_list) else h2_end
                            crimes.append(build_crime_entry(blocks[h3_i]['title'], [h3_i, h3_end], blocks[h3_i]['span_id']))
                        crime_groups.append(dict(
                            id=make_id('grp', f'{number}:{blocks[h2_i]["span_id"]}'),
                            title=h2_title,
                            crimes=crimes,
                        ))

        # 6. Any PPT crime not yet matched to a Word crime gets added cleanly so 0 PPT crimes are lost!
        unmatched_ppt = [pe for pe in ppt_crime_entries if not pe['matched']]
        if unmatched_ppt:
            extra_crimes = []
            for pe in unmatched_ppt:
                cname = pe['name']
                art_key = ybt_name_to_key.get(norm(cname))
                articles = [art_key] if art_key else []
                statute_ranges = []
                if art_key and art_key in ybt_ranges:
                    ys, ye, ytitle = ybt_ranges[art_key]
                    statute_ranges.append(dict(
                        article=format_article_label([art_key]),
                        title=ytitle,
                        range=append_spans(ybt_source, ys, ye),
                    ))
                short_tok = cname.rstrip('罪')
                rel_practice = [
                    dict(id=it['id'], title=it['title'])
                    for it in practice_items if len(short_tok) >= 2 and short_tok in it['title']
                ][:6]
                rel_cases = [
                    dict(id=it['id'], title=it['title'], chapter_id=it['chapter_id'], chapter_number=it['chapter_number'])
                    for it in case_items if len(short_tok) >= 2 and (short_tok in it['title'] or cname in it['preview'])
                ][:8]
                extra_crimes.append(dict(
                    id=make_id('crime', f'{number}:ppt:{pe["sec_num"]}'),
                    name=cname,
                    full_title=cname + (f'（{format_article_label(articles)}）' if articles else ''),
                    articles=articles,
                    article_label=format_article_label(articles),
                    has_lecture=False,
                    has_slides=True,
                    has_textbook=bool(pe['textbook']),
                    has_statutes=bool(statute_ranges),
                    lecture=None,
                    slides=pe['slides'],
                    textbook=pe['textbook'],
                    statutes=statute_ranges,
                    related_practice=rel_practice,
                    related_cases=rel_cases,
                ))
            crime_groups.append(dict(
                id=make_id('grp', f'{number}:ppt_extra'),
                title='重点补充罪名',
                crimes=extra_crimes,
            ))

        # Link each case back to all crimes in this chapter that reference it
        chapter_crimes = [c for g in crime_groups for c in g['crimes']]
        chapter_cases = []
        for ci in case_items:
            linked_crimes = [
                dict(
                    chapter_id=f'chapter.{number}',
                    chapter_number=number,
                    chapter_title=ch_title,
                    crime_id=c['id'],
                    name=c['name'],
                    article_label=c['article_label'],
                )
                for c in chapter_crimes
                if any(rc['id'] == ci['id'] for rc in c['related_cases'])
            ]
            chapter_cases.append(dict(
                id=ci['id'],
                title=ci['title'],
                chapter_id=f'chapter.{number}',
                chapter_number=number,
                chapter_title=ch_title,
                range=ci['range'],
                linked_crimes=linked_crimes,
            ))

        ch_crime_count = sum(len(g['crimes']) for g in crime_groups)
        total_crimes += ch_crime_count
        total_blocks += len(blocks)

        chapters.append(dict(
            id=f'chapter.{number}',
            number=number,
            title=ch_title,
            source=source['ref'],
            crime_count=ch_crime_count,
            ppt_section_count=len(ppt_entries),
            crime_groups=crime_groups,
            sections=sections,
            cases=chapter_cases,
            blocks=blocks,
        ))

    output = dict(
        version=2,
        title='刑法分论 · 章节与罪名课程',
        summary=dict(
            chapters=len(chapters),
            crimes=total_crimes,
            ppt_sections=len(ppt_sections_all),
            textbook_sections=len(tb_ranges),
            statute_articles=len(ybt_ranges),
            total_blocks=total_blocks,
        ),
        chapters=chapters,
        references=[
            dict(ref=s['ref'], title=s['title'], filename=s['filename'], category=source_category(s['filename']))
            for s in sources.values()
        ],
    )
    OUT.write_text(json.dumps(output, ensure_ascii=False), encoding='utf8')
    print(json.dumps(output['summary'], ensure_ascii=False))
    for ch in chapters:
        print(
            f"  Ch{ch['number']} {ch['title']}: "
            f"crimes={ch['crime_count']}, groups={len(ch['crime_groups'])}, "
            f"sections={len(ch['sections'])}, "
            f"with_slides={sum(c['has_slides'] for g in ch['crime_groups'] for c in g['crimes'])}, "
            f"with_tb={sum(c['has_textbook'] for g in ch['crime_groups'] for c in g['crimes'])}, "
            f"with_stat={sum(c['has_statutes'] for g in ch['crime_groups'] for c in g['crimes'])}"
        )


if __name__ == '__main__':
    main()
