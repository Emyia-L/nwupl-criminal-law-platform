"""Repeatable teacher-view retrieval baseline on all M2 seed documents."""
import json

from apps.api.app.settings import ROOT
from apps.api.app.research.catalog import indexed_case, indexed_source
from apps.api.app.research.search import search
from contracts.api import SearchRequest
from contracts.models import Crime, LegalSource, TeachingCase


def evaluate():
    seed = ROOT / 'content/seed'
    crimes = [Crime.model_validate_json(p.read_bytes()) for p in sorted((seed/'crimes').glob('*.json'))]
    docs = []
    for path in sorted((seed/'sources').glob('*.json')):
        source = LegalSource.model_validate_json(path.read_bytes())
        docs.append(indexed_source(source, [c.name for c in crimes if source.ref in c.source_refs]))
    for path in sorted((seed/'cases').glob('*/public.json')):
        case = TeachingCase.model_validate_json(path.read_bytes())
        docs.append(indexed_case(case, [c.name for c in crimes if c.ref.id in case.crime_ids]))
    runs = []
    for example in json.loads((ROOT/'content/evaluation/M2-retrieval.json').read_text('utf-8')):
        results = search(docs, SearchRequest(query=example['query'], mode=example['mode'], limit=3))
        ids = [hit.span.id for hit in results.items]
        expected = example['expected']
        rank = ids.index(expected)+1 if expected in ids else None
        runs.append({**example, 'top3': ids, 'rank': rank, 'passed': bool(rank) if expected else not ids})
    positive = [r for r in runs if r['expected']]
    return {'corpus':'教师可见的 5 份登记法源、3 个合成案例的公开材料。',
            'documents':len(docs), 'passages':sum(len(doc.spans) for doc in docs),
            'positive_queries':len(positive), 'hit_at_1':sum(r['rank']==1 for r in positive)/len(positive),
            'hit_at_3':sum(bool(r['rank']) for r in positive)/len(positive),
            'mrr_at_3':sum(1/r['rank'] for r in positive if r['rank'])/len(positive),
            'passed':all(r['passed'] for r in runs), 'queries':runs}


if __name__ == '__main__':
    result = evaluate()
    (ROOT/'docs/validation/M2-retrieval.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', 'utf-8')
    print({k:v for k,v in result.items() if k not in ('queries', 'corpus')})
    raise SystemExit(0 if result['passed'] else 1)
