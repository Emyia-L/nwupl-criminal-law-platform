"""Extract text in document order. Locations refer to the preserved original file."""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import re
from xml.etree import ElementTree

from pypdf import PdfReader
from contracts.models import SourceSpan

MAX_BYTES = 8 * 1024 * 1024
WORD = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
ARTICLE = re.compile(r'^第[零〇一二两三四五六七八九十百千万\d]+条(?:之[一二三四五六七八九十\d]+)?')


class ExtractionLimit(ValueError):
    pass


def docx_blocks(data):
    with ZipFile(BytesIO(data)) as archive:
        part = archive.getinfo('word/document.xml')
        if part.file_size > 16 * 1024 * 1024:
            raise ExtractionLimit('文档 XML 超出解析范围。')
        xml = archive.read(part)
    if b'<!DOCTYPE' in xml.upper():
        raise ExtractionLimit('暂不处理含文档类型声明的材料。')
    body = ElementTree.fromstring(xml).find(WORD + 'body')
    if body is None:
        raise ValueError('missing body')
    for index, paragraph in enumerate(body.iter(WORD + 'p'), 1):
        tokens = {WORD + 'tab': '\t', WORD + 'br': '\n', WORD + 'cr': '\n'}
        value = ''.join((n.text or '') if n.tag == WORD+'t' else tokens.get(n.tag, '') for n in paragraph.iter())
        yield f'正文第 {index} 段', None, value


def extract(filename, data, ref):
    suffix = Path(filename).suffix.lower()
    empty_pages = []
    try:
        if suffix == '.txt':
            encoding = 'utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
            content = data.decode(encoding)
            if '\x00' in content:
                raise ValueError('binary')
            blocks = ((f'第 {i} 行', None, line) for i, line in enumerate(content.splitlines(), 1))
        elif suffix == '.docx':
            blocks = docx_blocks(data)
        elif suffix == '.pdf':
            pdf = PdfReader(BytesIO(data))
            if pdf.is_encrypted:
                raise ExtractionLimit('加密 PDF 需要先解密。')
            def pages():
                for index, page in enumerate(pdf.pages, 1):
                    content = page.extract_text() or ''
                    if not content.strip():
                        empty_pages.append(index)
                    for line, value in enumerate(content.splitlines(), 1):
                        yield f'第 {index} 页，提取文本第 {line} 行', index, value
            blocks = pages()
        else:
            raise ExtractionLimit('仅支持 TXT、DOCX 和 PDF。')
        spans = []
        for location, page, value in blocks:
            value = value.strip()
            if not value:
                continue
            article = ARTICLE.match(value)
            if article:
                location += ' · ' + article.group()
            for offset in range(0, len(value), 2000):
                fragment = value[offset:offset+2000].strip()
                if not fragment:
                    continue
                if len(spans) >= 2000:
                    raise ExtractionLimit('材料超过 2000 个片段，请分卷导入。')
                locator = location if len(value) <= 2000 else f'{location}，字符 {offset+1}—{min(offset+2000,len(value))}'
                spans.append(SourceSpan(id=f'{ref.id}.s{len(spans)+1}', source=ref, locator=locator,
                                        page=page, text=fragment))
        if not spans:
            raise ExtractionLimit('未提取到正文；扫描件请提供带文本层的 PDF 或文字稿。')
        message = f'已提取 {len(spans)} 个片段。'
        if empty_pages:
            message += ' 无文本层或空白页：' + '、'.join(map(str, empty_pages)) + '。'
        return 'parsed', message, spans
    except ExtractionLimit as exc:
        return 'unsupported', f'{exc} 已保留原件。', []
    except Exception:
        return 'failed', '无法解析文件，请检查格式、完整性或文本编码（UTF-8 / UTF-16）。已保留原件。', []
