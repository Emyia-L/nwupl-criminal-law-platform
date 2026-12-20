"""Verify provenance exactly. Decide support conservatively, at passage scope only."""
import re
from contracts.research import CitationFinding
from .ranking import tokens, vector


def statement(value):
    return value.strip().rstrip('。！？.!?').strip()


def check_citation(documents, request):
    for doc in documents:
        if doc.entry.ref != request.source:
            continue
        for i, span in enumerate(doc.spans):
            if span.id != request.span_id:
                continue
            evidence = dict(source=doc.entry, context=doc.spans[max(0,i-1):i+2])
            if request.quoted_text not in span.text:
                return CitationFinding(existence='invalid', support='uncertain',
                    message='版本和片段存在，引文未逐字匹配。', **evidence)
            claim, quote = statement(request.claim), statement(request.quoted_text)
            if claim == quote == statement(span.text):
                support, message = 'supports', '论点逐字复述本片段。仅确认文字表述，适用条件须结合完整来源核对。'
            elif claim != quote and (re.sub('不|未', '', claim, count=1) == quote
                                     or re.sub('不|未', '', quote, count=1) == claim):
                support, message = 'unsupported', '论点与引文的否定表述相反。'
            else:
                body_terms, claim_terms = tokens(quote), tokens(claim)
                similarity = float(vector(quote, body_terms) @ vector(claim, claim_terms))
                if not (body_terms.keys() & claim_terms.keys()) and similarity < .12:
                    support, message = 'uncertain', '未找到可核对的文字或主题对应关系，需要另查依据或人工核实。'
                else:
                    support, message = 'uncertain', '引文存在，仍需核对上下文、限定条件和推论。'
            return CitationFinding(existence='verified', support=support, message=message, **evidence)
    return CitationFinding(existence='invalid', support='uncertain', message='在可访问的指定版本中未找到该片段。')
