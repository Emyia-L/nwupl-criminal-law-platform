"""Build a portable library from verified extracts, then import it in one transaction."""
import argparse
from datetime import datetime
import gzip
from hashlib import file_digest
import json
from pathlib import Path
import re

from sqlalchemy import create_engine, insert, select, text
from sqlalchemy.orm import Session

from apps.api.app.settings import ROOT, Settings
from apps.api.app.storage.models import ContentVersion, SourceSpanRecord
from apps.api.app.storage.seed import digest, SeedConflict
from contracts.models import LegalSource, SourceSpan, VersionRef

PACKAGE = ROOT / 'content/materials/verified-library.jsonl.gz'
URL = re.compile(r"""https?://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+""", re.I)


def word_links(path):
    from docx import Document
    doc = Document(path)
    locations = {}

    def collect(location, paragraphs):
        links = [link.url for p in paragraphs for link in p.hyperlinks
                 if link.url.lower().startswith(('https://', 'http://'))]
        if links:
            locations[location] = links

    for index, paragraph in enumerate(doc.paragraphs, 1):
        collect(f'正文第{index}段', [paragraph])
    for i, table in enumerate(doc.tables, 1):
        for j, row in enumerate(table.rows, 1):
            collect(f'表{i}第{j}行', [p for cell in row.cells for p in cell.paragraphs])
    return locations


def build(manifest, reviewed_at, output):
    if reviewed_at.utcoffset() is None:
        raise ValueError('reviewed-at requires timezone')
    rows = json.loads(manifest.read_text('utf8'))
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_suffix('.tmp')
    seen = set()
    try:
        with gzip.open(tmp, 'wt', encoding='utf8') as stream:
            for row in rows:
                extract = json.loads((manifest.parent / Path(row['extracted_file']).name).read_text('utf8'))
                path = Path(extract['file'])
                with path.open('rb') as original:
                    checksum = file_digest(original, 'sha256').hexdigest()
                if (checksum != row['sha256'] or checksum != extract['sha256'] or checksum in seen
                        or len(extract['units']) != row['units']
                        or sum(len(u['text']) for u in extract['units']) != row['characters']):
                    raise ValueError(f'提取清单与原件不一致 {path.name}')
                seen.add(checksum)
                links = word_links(path) if path.suffix.lower() == '.docx' else {}
                ref = VersionRef(id='reading.' + checksum, version=1)
                spans = []
                for n, unit in enumerate(extract['units'], 1):
                    body, location = unit['text'].strip(), unit['location']
                    if not body:
                        continue
                    urls = dict.fromkeys([*links.pop(location, []), *URL.findall(body)])
                    page = re.fullmatch(r'(?:PDF|幻灯片)第(\d+)页', location)
                    heading = re.match(r'^\s*(第[零〇一二三四五六七八九十百千\d]+条(?:之[一二三四五六七八九十]+)?)(?=\s|[【（(])', body)
                    spans.append(SourceSpan(id=f'{ref.id}.{n}', source=ref, text=body, urls=list(urls),
                        locator=location + (' · ' + heading[1] if heading else ''), page=int(page[1]) if page else None))
                if links or len(spans) != row['units'] - row['empty_units']:
                    raise ValueError(f'片段或链接定位失败 {path.name}')
                source = LegalSource(ref=ref, title=path.stem, filename=path.name, kind='course_material',
                    url=extract.get('url') or None, verified_on=reviewed_at.date(), verification='passage_checked',
                    consolidation_note='项目方已核对所供文本。引用时请结合原文位置、案发时间和适用版本。',
                    review=dict(status='published', reviewer_id='project_owner', reviewed_at=reviewed_at), spans=spans)
                stream.write(source.model_dump_json() + '\n')
        tmp.replace(output)
    finally:
        tmp.unlink(missing_ok=True)


def import_library(session, package):
    session.execute(text('SELECT pg_advisory_xact_lock(336471133260)'))
    result = dict(inserted=0, unchanged=0, spans=0, linked_spans=0, links=0)
    with gzip.open(package, 'rt', encoding='utf8') as stream:
        for line in stream:
            source = LegalSource.model_validate_json(line)
            if source.review.status != 'published' or not source.ref.id.startswith('reading.'):
                raise SeedConflict('EXPECTED_REVIEWED_READING')
            key = ('source', source.ref.id, source.ref.version)
            payload = source.model_dump(mode='json')
            fingerprint = digest(payload)
            existing = session.get(ContentVersion, key)
            spans = [dict(id=s.id, source_kind='source', source_id=key[1], source_version=key[2],
                          locator=s.locator, text=s.text, page=s.page) for s in source.spans]
            if existing:
                if (existing.checksum != fingerprint or digest(existing.payload) != fingerprint
                        or existing.status != 'published' or existing.access_scope != 'public'):
                    raise SeedConflict('EXISTING_LIBRARY_VERSION_CONFLICT')
                stored = session.scalars(select(SourceSpanRecord).where(SourceSpanRecord.source_kind=='source',
                    SourceSpanRecord.source_id==key[1], SourceSpanRecord.source_version==key[2]))
                expected = {s['id']: s for s in spans}
                for record in stored:
                    values = expected.pop(record.id, None)
                    if not values or any(getattr(record, k) != v for k,v in values.items()):
                        raise SeedConflict('LIBRARY_SPAN_MISMATCH')
                if expected:
                    raise SeedConflict('LIBRARY_SPAN_MISSING')
                result['unchanged'] += 1
            else:
                session.add(ContentVersion(kind='source', id=key[1], version=key[2], payload=payload,
                    checksum=fingerprint, status='published', access_scope='public'))
                session.flush()
                session.execute(insert(SourceSpanRecord), spans)
                result['inserted'] += 1
            result['spans'] += len(spans)
            result['linked_spans'] += sum(bool(s.urls) for s in source.spans)
            result['links'] += sum(len(s.urls) for s in source.spans)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    prepare = commands.add_parser('build')
    prepare.add_argument('manifest', type=Path)
    prepare.add_argument('--reviewed-at', type=datetime.fromisoformat, required=True)
    parser.add_argument('--package', type=Path, default=PACKAGE)
    commands.add_parser('import')
    args = parser.parse_args()
    if args.action == 'build':
        build(args.manifest, args.reviewed_at, args.package)
    else:
        engine = create_engine(Settings().database_url.get_secret_value(), hide_parameters=True)
        with Session(engine) as db, db.begin():
            result = import_library(db, args.package)
        print(json.dumps(result))
