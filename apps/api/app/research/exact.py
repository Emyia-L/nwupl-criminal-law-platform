"""Parse identifiers before free text so a missing exact lookup stays empty."""
from dataclasses import dataclass
from pathlib import PurePosixPath
import re
import unicodedata

DIGITS = dict(zip('零一二三四五六七八九', range(10))) | {'两': 2, '〇': 0}
UNITS = {'十': 10, '百': 100, '千': 1000}
NUMBER = r'[0-9零〇一二两三四五六七八九十百千]+'
ARTICLE = re.compile(rf'第({NUMBER})条(?:之({NUMBER}))?')
ARTICLE_QUERY = re.compile(rf'(?P<title>.*?)第?({NUMBER})条(?:之({NUMBER}))?')


def clean(value):
    return re.sub(r'[\s《》]', '', unicodedata.normalize('NFKC', value)).casefold()


def number(value):
    if not value:
        return 0
    if value.isdecimal():
        return int(value)
    total = part = 0
    for char in value:
        if char in UNITS:
            total += (part or 1) * UNITS[char]
            part = 0
        elif char in DIGITS:
            part = part * 10 + DIGITS[char]
        else:
            return -1
    return total + part


@dataclass
class ExactQuery:
    value: str
    kind: str
    title: str = ''
    article: tuple[int, int] | None = None


def parse_exact(query, documents):
    value = clean(query)
    article = ARTICLE_QUERY.fullmatch(value)
    if article:
        return ExactQuery(value, 'article', article[1], (number(article[2]), number(article[3])))
    if value.isdecimal():
        return ExactQuery(value, 'article', article=(int(value), 0))
    if any(value == clean(name).removesuffix('罪') for doc in documents for name in doc.entry.crime_names):
        return ExactQuery(value + '罪', 'crime')
    if re.fullmatch(r'[^。，？?]{1,16}罪', value) and not re.search(r'什么|怎么|如何|是否|哪|构成|涉嫌|属于|可能|算不算', value):
        return ExactQuery(value, 'crime')
    if re.search(r'\.(pdf|docx|pptx|txt|json)$', value):
        return ExactQuery(value, 'file')
    if re.fullmatch(r'[a-z][a-z0-9_.:-]*\d[a-z0-9_.:-]*', value):
        return ExactQuery(value, 'identifier')
    for doc in documents:
        if value in (clean(doc.entry.ref.id), clean(doc.entry.title)):
            return ExactQuery(value, 'identifier')
    return None


def matches(exact, doc, span):
    entry, value = doc.entry, exact.value
    if exact.kind == 'article':
        # Only headings/locators identify an article; references in the body do not.
        return exact.title in clean(entry.title) and any(
            (number(m[1]), number(m[2])) == exact.article for m in ARTICLE.finditer(clean(span.locator)))
    if exact.kind == 'file':
        return value in {clean(entry.filename), clean(PurePosixPath(entry.filename).name)}
    if exact.kind == 'crime':
        return (value in map(clean, entry.crime_names) or value == clean(entry.title)
                or (entry.category == 'course_material' and value in clean(span.text)))
    return value in {clean(entry.ref.id), clean(span.id), clean(entry.title), clean(entry.filename)}
