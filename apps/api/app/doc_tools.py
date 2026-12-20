"""Zero-external-wheel OpenXML (.pptx) generator & multi-format courseware (.pptx/.docx/.pdf) preview parser."""
from __future__ import annotations

import io
import re
import zipfile
from html import escape as xml_escape
from pathlib import Path
import xml.etree.ElementTree as ET


def _strip_ns(tag: str) -> str:
    return tag.rsplit('}', 1)[-1] if '}' in tag else tag


def parse_pptx_bytes(data: bytes) -> dict:
    """Extract structured slides (title, bullets, notes) from a .pptx archive."""
    slides: list[dict] = []
    with zipfile.ZipFile(io.BytesIO(data), 'r') as zf:
        names = zf.namelist()
        slide_entries: list[tuple[int, str]] = []
        for name in names:
            m = re.match(r'^ppt/slides/slide(\d+)\.xml$', name)
            if m:
                slide_entries.append((int(m.group(1)), name))
        slide_entries.sort(key=lambda item: item[0])

        for idx, slide_path in slide_entries:
            xml_bytes = zf.read(slide_path)
            root = ET.fromstring(xml_bytes)
            title = ''
            bullets: list[str] = []

            for elem in root.iter():
                tag = _strip_ns(elem.tag)
                if tag == 'sp':
                    is_title_shape = False
                    skip_decor = False
                    for sub in elem.iter():
                        sub_tag = _strip_ns(sub.tag)
                        if sub_tag == 'cNvPr' and sub.attrib.get('name') == 'Header Ribbon':
                            skip_decor = True
                        if sub_tag == 'ph':
                            ph_type = sub.attrib.get('type', '')
                            if ph_type in ('title', 'ctrTitle'):
                                is_title_shape = True
                    if skip_decor:
                        continue
                    paragraphs: list[str] = []
                    for p in elem.iter():
                        if _strip_ns(p.tag) == 'p':
                            runs = [t.text for t in p.iter() if _strip_ns(t.tag) == 't' and t.text]
                            line = ''.join(runs).strip()
                            if line:
                                paragraphs.append(line)
                    if not paragraphs:
                        continue
                    if is_title_shape and not title:
                        title = paragraphs[0]
                        bullets.extend(paragraphs[1:])
                    else:
                        bullets.extend(paragraphs)
                elif tag == 'tbl':
                    for tr in elem:
                        if _strip_ns(tr.tag) != 'tr':
                            continue
                        cells: list[str] = []
                        for tc in tr:
                            if _strip_ns(tc.tag) != 'tc':
                                continue
                            runs = [t.text for t in tc.iter() if _strip_ns(t.tag) == 't' and t.text]
                            cell_txt = ''.join(runs).strip()
                            if cell_txt:
                                cells.append(cell_txt)
                        if cells:
                            bullets.append(' ｜ '.join(cells))

            if not title and bullets:
                title = bullets.pop(0)
            if not title:
                title = f'第 {idx} 页幻灯片'

            # Deduplicate consecutive identical lines
            dedup_bullets: list[str] = []
            for b in bullets:
                if not dedup_bullets or dedup_bullets[-1] != b:
                    dedup_bullets.append(b)

            notes = ''
            note_path = f'ppt/notesSlides/notesSlide{idx}.xml'
            if note_path in names:
                try:
                    nroot = ET.fromstring(zf.read(note_path))
                    nlines: list[str] = []
                    for p in nroot.iter():
                        if _strip_ns(p.tag) == 'p':
                            runs = [t.text for t in p.iter() if _strip_ns(t.tag) == 't' and t.text]
                            line = ''.join(runs).strip()
                            if line and not line.isdigit():
                                nlines.append(line)
                    notes = '\n'.join(nlines)
                except Exception:
                    notes = ''

            slides.append({
                'index': len(slides) + 1,
                'title': title[:160],
                'bullets': dedup_bullets[:30],
                'speaker_notes': notes[:1500],
            })

    if not slides:
        slides.append({
            'index': 1,
            'title': '课件封面',
            'bullets': ['该演示文稿主要由图形或图片组成，可点击“下载原文件”在本地完整查看。'],
            'speaker_notes': '',
        })
    return {
        'format': 'slides',
        'slide_count': len(slides),
        'slides': slides,
    }


def _parse_docx_xml_fallback(data: bytes) -> dict:
    sections: list[dict] = []
    current_heading = '正文内容'
    current_paras: list[str] = []
    with zipfile.ZipFile(io.BytesIO(data), 'r') as zf:
        root = ET.fromstring(zf.read('word/document.xml'))
        for p in root.iter():
            if _strip_ns(p.tag) == 'p':
                runs = [t.text for t in p.iter() if _strip_ns(t.tag) == 't' and t.text]
                line = ''.join(runs).strip()
                if not line:
                    continue
                if len(line) <= 36 and re.match(r'^([第章节篇一二三四五六七八九十\d]+[、.．\s]|【.+】)', line):
                    if current_paras:
                        sections.append({'heading': current_heading, 'paragraphs': current_paras})
                        current_paras = []
                    current_heading = line
                else:
                    current_paras.append(line)
    if current_paras or not sections:
        sections.append({'heading': current_heading, 'paragraphs': current_paras or ['（文档无文字段落）']})
    return {'format': 'document', 'section_count': len(sections), 'sections': sections}


def parse_docx_bytes(data: bytes) -> dict:
    """Extract heading-grouped paragraphs and tables from a .docx file."""
    try:
        import docx  # type: ignore

        doc = docx.Document(io.BytesIO(data))
        sections: list[dict] = []
        current_heading = '文档导读'
        current_paras: list[str] = []

        for para in doc.paragraphs:
            txt = (para.text or '').strip()
            if not txt:
                continue
            style_name = (para.style.name if para.style else '').lower()
            is_heading = 'heading' in style_name or 'title' in style_name or (
                len(txt) <= 42 and bool(re.match(r'^(第[一二三四五六七八九十百\d]+[章节篇条]|[一二三四五六七八九十]+、|【.+】)', txt))
            )
            if is_heading:
                if current_paras:
                    sections.append({'heading': current_heading, 'paragraphs': current_paras})
                    current_paras = []
                current_heading = txt[:140]
            else:
                current_paras.append(txt)

        for tbl_idx, table in enumerate(doc.tables, start=1):
            rows_txt: list[str] = []
            for row in table.rows:
                cells = [c.text.strip().replace('\n', ' ') for c in row.cells if c.text.strip()]
                if cells:
                    rows_txt.append(' ｜ '.join(cells))
            if rows_txt:
                if current_paras:
                    sections.append({'heading': current_heading, 'paragraphs': current_paras})
                    current_paras = []
                sections.append({'heading': f'附表 {tbl_idx}', 'paragraphs': rows_txt[:60]})
                current_heading = '续文'

        if current_paras or not sections:
            sections.append({'heading': current_heading, 'paragraphs': current_paras or ['（文档无文字内容）']})

        return {
            'format': 'document',
            'section_count': len(sections),
            'sections': sections[:120],
        }
    except Exception:
        return _parse_docx_xml_fallback(data)


def parse_pdf_bytes(data: bytes) -> dict:
    """Extract per-page text from PDF while flagging inline browser PDF preview support."""
    pages: list[dict] = []
    total_pages = 0
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(io.BytesIO(data))
        total_pages = len(reader.pages)
        for idx, page in enumerate(reader.pages[:50], start=1):
            raw_txt = (page.extract_text() or '').strip()
            lines = [ln.strip() for ln in raw_txt.splitlines() if ln.strip()]
            pages.append({
                'index': idx,
                'text': '\n'.join(lines) if lines else '（本页为扫描图像或版式页，请切换至“原版 PDF 阅览”模式查看）',
            })
    except Exception:
        pages.append({
            'index': 1,
            'text': '（已启用原版 PDF 内嵌阅览模式，可直接在页面内翻阅原件）',
        })
        total_pages = 1

    return {
        'format': 'pdf',
        'page_count': total_pages or len(pages),
        'inline_pdf': True,
        'pages': pages,
    }


def _extract_legacy_binary_strings(data: bytes) -> list[str]:
    """Best-effort UTF-16LE / UTF-8 text extraction for legacy .ppt / .doc binary files."""
    chunks: list[str] = []
    try:
        decoded16 = data.decode('utf-16le', errors='ignore')
        for m in re.findall(r'[\u4e00-\u9fffA-Za-z0-9，。、；：？！“”‘’（）《》【】—…·\-\s]{6,}', decoded16):
            cleaned = ' '.join(m.split()).strip()
            if len(cleaned) >= 6 and any('\u4e00' <= ch <= '\u9fff' for ch in cleaned):
                chunks.append(cleaned)
    except Exception:
        pass
    return chunks[:80]


def parse_uploaded_document(filename: str, data: bytes) -> tuple[str, str, dict]:
    """Return (kind, mime_type, preview_payload) for uploaded classroom files."""
    ext = Path(filename).suffix.lower()
    if ext == '.pptx':
        try:
            payload = parse_pptx_bytes(data)
        except Exception:
            payload = {
                'format': 'slides',
                'slide_count': 1,
                'slides': [{'index': 1, 'title': filename, 'bullets': ['演示文稿解析完成，可下载原件查看。'], 'speaker_notes': ''}],
            }
        return 'ppt', 'application/vnd.openxmlformats-officedocument.presentationml.presentation', payload

    if ext == '.ppt':
        if zipfile.is_zipfile(io.BytesIO(data)):
            return 'ppt', 'application/vnd.ms-powerpoint', parse_pptx_bytes(data)
        extracted = _extract_legacy_binary_strings(data)
        slides = []
        if extracted:
            for i in range(0, len(extracted), 5):
                group = extracted[i:i + 5]
                slides.append({
                    'index': len(slides) + 1,
                    'title': group[0][:80],
                    'bullets': group[1:] or ['（旧版 .ppt 摘录内容，建议另存为 .pptx 获得完整版式）'],
                    'speaker_notes': '',
                })
        else:
            slides.append({
                'index': 1,
                'title': filename,
                'bullets': ['此文件为旧版二进制 .ppt 格式，已存入课堂资源库，可下载原件或转换为 .pptx 上传以获得最佳放映体验。'],
                'speaker_notes': '',
            })
        return 'ppt', 'application/vnd.ms-powerpoint', {'format': 'slides', 'slide_count': len(slides), 'slides': slides}

    if ext == '.docx':
        try:
            payload = parse_docx_bytes(data)
        except Exception:
            payload = {'format': 'document', 'section_count': 1, 'sections': [{'heading': filename, 'paragraphs': ['文档已上传，可下载原件查看。']}]}
        return 'word', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', payload

    if ext == '.doc':
        if zipfile.is_zipfile(io.BytesIO(data)):
            return 'word', 'application/msword', parse_docx_bytes(data)
        extracted = _extract_legacy_binary_strings(data)
        return 'word', 'application/msword', {
            'format': 'document',
            'section_count': 1,
            'sections': [{
                'heading': filename,
                'paragraphs': extracted or ['此文件为旧版二进制 .doc 格式，已保存至课堂资源库，可下载原件阅览。'],
            }],
        }

    if ext == '.pdf':
        return 'pdf', 'application/pdf', parse_pdf_bytes(data)

    # Plain text / markdown fallback
    text = ''
    for enc in ('utf-8', 'gb18030'):
        try:
            text = data.decode(enc)
            break
        except Exception:
            continue
    if not text:
        text = data.decode('utf-8', errors='replace')
    paras = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return 'text', 'text/plain; charset=utf-8', {
        'format': 'document',
        'section_count': 1,
        'sections': [{'heading': filename, 'paragraphs': paras[:200] or ['（空文本文件）']}],
    }


def _build_slide_xml(slide: dict, deck_title: str, total_slides: int) -> str:
    idx = int(slide.get('index', 1))
    title = xml_escape(str(slide.get('title', f'第 {idx} 页')))
    bullets = [str(b).strip() for b in slide.get('bullets', []) if str(b).strip()]
    task_prompt = str(slide.get('task_prompt', '') or '').strip()
    header_tag = xml_escape(f'{deck_title}  ·  卷页 {idx} / {total_slides}')

    bullet_paras = []
    for item in bullets[:7]:
        safe_item = xml_escape(f'◆  {item}')
        bullet_paras.append(f"""
          <a:p>
            <a:pPr marL="228600" indent="-228600" spcBef="100000">
              <a:lnSpc><a:spcPct val="130000"/></a:lnSpc>
            </a:pPr>
            <a:r>
              <a:rPr lang="zh-CN" sz="1800" dirty="0">
                <a:solidFill><a:srgbClr val="231E1A"/></a:solidFill>
                <a:latin typeface="STKaiti"/>
                <a:ea typeface="STKaiti"/>
              </a:rPr>
              <a:t>{safe_item}</a:t>
            </a:r>
          </a:p>""")
    if not bullet_paras:
        bullet_paras.append("""
          <a:p>
            <a:r>
              <a:rPr lang="zh-CN" sz="1800"><a:solidFill><a:srgbClr val="231E1A"/></a:solidFill></a:rPr>
              <a:t>◆  课堂专题讲授要点</a:t>
            </a:r>
          </a:p>""")

    task_shape = ''
    body_cy = '4550000'
    if task_prompt:
        body_cy = '3550000'
        safe_task = xml_escape(f'【研习任务】{task_prompt}')
        task_shape = f"""
      <p:sp>
        <p:nvSpPr>
          <p:cNvPr id="5" name="Task Callout"/>
          <p:cNvSpPr/>
          <p:nvPr/>
        </p:nvSpPr>
        <p:spPr>
          <a:xfrm>
            <a:off x="685800" y="5420000"/>
            <a:ext cx="10820400" cy="1020000"/>
          </a:xfrm>
          <a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
          <a:solidFill><a:srgbClr val="F2E4C9"/></a:solidFill>
          <a:ln w="19050"><a:solidFill><a:srgbClr val="B32C22"/></a:solidFill></a:ln>
        </p:spPr>
        <p:txBody>
          <a:bodyPr wrap="square" lIns="182880" tIns="114300" rIns="182880" bIns="114300" anchor="ctr"/>
          <a:lstStyle/>
          <a:p>
            <a:r>
              <a:rPr lang="zh-CN" sz="1550" b="1" dirty="0">
                <a:solidFill><a:srgbClr val="8F2018"/></a:solidFill>
                <a:latin typeface="STKaiti"/>
                <a:ea typeface="STKaiti"/>
              </a:rPr>
              <a:t>{safe_task}</a:t>
            </a:r>
          </a:p>
        </p:txBody>
      </p:sp>"""

    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
       xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
       xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld>
    <p:bg>
      <p:bgPr>
        <a:solidFill><a:srgbClr val="FAF3E0"/></a:solidFill>
        <a:effectLst/>
      </p:bgPr>
    </p:bg>
    <p:spTree>
      <p:nvGrpSpPr>
        <p:cNvPr id="1" name=""/>
        <p:cNvGrpSpPr/>
        <p:nvPr/>
      </p:nvGrpSpPr>
      <p:grpSpPr>
        <a:xfrm>
          <a:off x="0" y="0"/>
          <a:ext cx="0" cy="0"/>
          <a:chOff x="0" y="0"/>
          <a:chExt cx="0" cy="0"/>
        </a:xfrm>
      </p:grpSpPr>
      <p:sp>
        <p:nvSpPr>
          <p:cNvPr id="2" name="Header Ribbon"/>
          <p:cNvSpPr/>
          <p:nvPr/>
        </p:nvSpPr>
        <p:spPr>
          <a:xfrm>
            <a:off x="0" y="0"/>
            <a:ext cx="12192000" cy="420000"/>
          </a:xfrm>
          <a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
          <a:solidFill><a:srgbClr val="9E271E"/></a:solidFill>
        </p:spPr>
        <p:txBody>
          <a:bodyPr lIns="685800" anchor="ctr"/>
          <a:lstStyle/>
          <a:p>
            <a:r>
              <a:rPr lang="zh-CN" sz="1200" b="1" dirty="0">
                <a:solidFill><a:srgbClr val="FAF3E0"/></a:solidFill>
                <a:latin typeface="STKaiti"/>
                <a:ea typeface="STKaiti"/>
              </a:rPr>
              <a:t>{header_tag}</a:t>
            </a:r>
          </a:p>
        </p:txBody>
      </p:sp>
      <p:sp>
        <p:nvSpPr>
          <p:cNvPr id="3" name="Title 1"/>
          <p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>
          <p:nvPr><p:ph type="title"/></p:nvPr>
        </p:nvSpPr>
        <p:spPr>
          <a:xfrm>
            <a:off x="685800" y="640000"/>
            <a:ext cx="10820400" cy="900000"/>
          </a:xfrm>
          <a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
        </p:spPr>
        <p:txBody>
          <a:bodyPr anchor="ctr"/>
          <a:lstStyle/>
          <a:p>
            <a:r>
              <a:rPr lang="zh-CN" sz="2800" b="1" dirty="0">
                <a:solidFill><a:srgbClr val="1E1814"/></a:solidFill>
                <a:latin typeface="STKaiti"/>
                <a:ea typeface="STKaiti"/>
              </a:rPr>
              <a:t>{title}</a:t>
            </a:r>
          </a:p>
        </p:txBody>
      </p:sp>
      <p:sp>
        <p:nvSpPr>
          <p:cNvPr id="4" name="Content Placeholder 2"/>
          <p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>
          <p:nvPr><p:ph idx="1"/></p:nvPr>
        </p:nvSpPr>
        <p:spPr>
          <a:xfrm>
            <a:off x="685800" y="1680000"/>
            <a:ext cx="10820400" cy="{body_cy}"/>
          </a:xfrm>
          <a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
          <a:solidFill><a:srgbClr val="FFFDF7"/></a:solidFill>
          <a:ln w="12700"><a:solidFill><a:srgbClr val="CBB793"/></a:solidFill></a:ln>
        </p:spPr>
        <p:txBody>
          <a:bodyPr wrap="square" lIns="274320" tIns="228600" rIns="274320" bIns="228600"/>
          <a:lstStyle/>
          {''.join(bullet_paras)}
        </p:txBody>
      </p:sp>{task_shape}
    </p:spTree>
  </p:cSld>
  <p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:sld>"""


def build_pptx_bytes(deck: dict) -> bytes:
    """Create a valid OpenXML .pptx archive from a structured deck dictionary."""
    deck_title = str(deck.get('title', '刑法专题教学课件'))
    slides = deck.get('slides') or [
        {'index': 1, 'title': deck_title, 'bullets': ['专题讲授与课堂研习任务'], 'task_prompt': ''}
    ]
    total = len(slides)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        slide_overrides = '\n'.join(
            f'  <Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
            for i in range(1, total + 1)
        )
        zf.writestr(
            '[Content_Types].xml',
            f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>
  <Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>
  <Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>
  <Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>
{slide_overrides}
</Types>""",
        )

        zf.writestr(
            '_rels/.rels',
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>
</Relationships>""",
        )

        sld_id_entries = '\n'.join(
            f'    <p:sldId id="{255 + i}" r:id="rId{i + 2}"/>'
            for i in range(1, total + 1)
        )
        zf.writestr(
            'ppt/presentation.xml',
            f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
                xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
                xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:sldMasterIdLst>
    <p:sldMasterId id="2147483648" r:id="rId1"/>
  </p:sldMasterIdLst>
  <p:sldIdLst>
{sld_id_entries}
  </p:sldIdLst>
  <p:sldSz cx="12192000" cy="6858000"/>
  <p:notesSz cx="6858000" cy="9144000"/>
</p:presentation>""",
        )

        pres_rels = '\n'.join(
            f'  <Relationship Id="rId{i + 2}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>'
            for i in range(1, total + 1)
        )
        zf.writestr(
            'ppt/_rels/presentation.xml.rels',
            f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="theme/theme1.xml"/>
{pres_rels}
</Relationships>""",
        )

        zf.writestr(
            'ppt/theme/theme1.xml',
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="NWUPL Ancient Codex">
  <a:themeElements>
    <a:clrScheme name="Codex">
      <a:dk1><a:srgbClr val="231E1A"/></a:dk1>
      <a:lt1><a:srgbClr val="FAF3E0"/></a:lt1>
      <a:dk2><a:srgbClr val="3D3228"/></a:dk2>
      <a:lt2><a:srgbClr val="F2E4C9"/></a:lt2>
      <a:accent1><a:srgbClr val="B32C22"/></a:accent1>
      <a:accent2><a:srgbClr val="8C6239"/></a:accent2>
      <a:accent3><a:srgbClr val="5C4B3B"/></a:accent3>
      <a:accent4><a:srgbClr val="A64B2A"/></a:accent4>
      <a:accent5><a:srgbClr val="6E5D4F"/></a:accent5>
      <a:accent6><a:srgbClr val="9E271E"/></a:accent6>
      <a:hlink><a:srgbClr val="B32C22"/></a:hlink>
      <a:folHlink><a:srgbClr val="7A2019"/></a:folHlink>
    </a:clrScheme>
    <a:fontScheme name="CodexFonts">
      <a:majorFont><a:latin typeface="STKaiti"/><a:ea typeface="STKaiti"/><a:cs typeface="STKaiti"/></a:majorFont>
      <a:minorFont><a:latin typeface="STKaiti"/><a:ea typeface="STKaiti"/><a:cs typeface="STKaiti"/></a:minorFont>
    </a:fontScheme>
    <a:fmtScheme name="CodexFmt">
      <a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>
      <a:lnStyleLst><a:ln w="12700"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>
      <a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>
      <a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst>
    </a:fmtScheme>
  </a:themeElements>
</a:theme>""",
        )

        zf.writestr(
            'ppt/slideMasters/slideMaster1.xml',
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
             xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
             xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld>
    <p:spTree>
      <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
      <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
    </p:spTree>
  </p:cSld>
  <p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>
  <p:sldLayoutIdLst>
    <p:sldLayoutId id="2147483649" r:id="rId1"/>
  </p:sldLayoutIdLst>
</p:sldMaster>""",
        )

        zf.writestr(
            'ppt/slideMasters/_rels/slideMaster1.xml.rels',
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>
</Relationships>""",
        )

        zf.writestr(
            'ppt/slideLayouts/slideLayout1.xml',
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
             xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
             xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="titleAndObj" preserve="1">
  <p:cSld name="Title and Content">
    <p:spTree>
      <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
      <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
    </p:spTree>
  </p:cSld>
  <p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:sldLayout>""",
        )

        zf.writestr(
            'ppt/slideLayouts/_rels/slideLayout1.xml.rels',
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>
</Relationships>""",
        )

        slide_rel_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
</Relationships>"""

        for i, s in enumerate(slides, start=1):
            slide_obj = {**s, 'index': i}
            zf.writestr(f'ppt/slides/slide{i}.xml', _build_slide_xml(slide_obj, deck_title, total))
            zf.writestr(f'ppt/slides/_rels/slide{i}.xml.rels', slide_rel_xml)

    return buf.getvalue()
