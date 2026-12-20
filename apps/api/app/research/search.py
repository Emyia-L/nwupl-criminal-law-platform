from contracts.api import SearchHit, SearchResults
from contracts.models import Citation
from .exact import ExactQuery, clean, matches, parse_exact
from .ranking import hybrid


def applicability(entry, request):
    notes = [entry.note]
    if request.occurred_on:
        if entry.effective_on and request.occurred_on < entry.effective_on:
            notes.append(f'所选日期 {request.occurred_on} 早于登记施行日 {entry.effective_on}。')
        elif entry.effective_until and request.occurred_on > entry.effective_until:
            notes.append(f'所选日期 {request.occurred_on} 晚于登记截止日 {entry.effective_until}。')
        else:
            notes.append(f'须核对 {request.occurred_on} 时的适用版本和效力。')
    if request.jurisdiction:
        notes.append(f'查询地域为“{request.jurisdiction}”，资料登记地域为“{entry.jurisdiction or "待核实"}”。')
    return ' '.join(notes)


def search(documents, request):
    keys = set(request.source_version_ids)
    docs = [d for d in documents if not keys or f'{d.entry.ref.id}:v{d.entry.ref.version}' in keys]
    if request.category:
        docs = [doc for doc in docs if doc.entry.category == request.category]
    passages = [(d,s) for d in docs for s in d.spans]
    exact = parse_exact(request.query, docs) if request.mode != 'hybrid' else None
    if exact or request.mode == 'exact':
        method = 'exact'
        exact = exact or ExactQuery(clean(request.query), 'identifier')
        matched = [(d,s) for d,s in passages if matches(exact, d, s)]
        if exact.kind in {'crime', 'article'}:
            priority = {'statute':0, 'judicial_interpretation':1}
            matched.sort(key=lambda pair: priority.get(pair[0].entry.category, 2))
        hits = [(pair, {}) for pair in matched]
    else:
        method = 'hybrid'
        count = len(passages) if request.occurred_on else request.limit
        hits = hybrid(request.query, passages, count)
    if request.occurred_on:
        # Preserve relevance order within each group, including undated sources.
        # Keep out-of-window versions available for historical comparison.
        def outside_window(hit):
            entry = hit[0][0].entry
            return bool((entry.effective_on and request.occurred_on < entry.effective_on)
                        or (entry.effective_until and request.occurred_on > entry.effective_until))
        hits.sort(key=outside_window)
    return SearchResults(items=[SearchHit(span=span, title=doc.entry.title, source=doc.entry,
        citation=Citation(span_id=span.id, quoted_text=span.text, claim=request.query, existence='verified'),
        applicability_note=applicability(doc.entry, request), method=method, scores=scores)
        for (doc,span),scores in hits[:request.limit]])
