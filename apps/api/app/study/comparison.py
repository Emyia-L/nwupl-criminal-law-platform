from contracts.models import Citation
from contracts.study import CompareView, Evidence
from ..errors import ApiFailure
from .editions import content


def compare(row, request):
    selected = set(request.crime_ids)
    if len(selected) != len(request.crime_ids):
        raise ApiFailure('VALIDATION_ERROR',422,'请选择不同的罪名。')
    for pair in content(row).comparisons:
        if set(pair.crimes) != selected:
            continue
        ids = dict.fromkeys(s for dimension in pair.dimensions for s in dimension.source_ids)
        sources = [Evidence.model_validate(row.payload['sources'][s]) for s in ids]
        return CompareView(edition=row.version, answer=getattr(pair.levels, request.depth), revealed=True,
            dimensions=pair.dimensions, evidence=sources, citations=[Citation(span_id=e.span.id,
            quoted_text=e.span.text,claim='对比所用资料',existence='verified') for e in sources])
    raise ApiFailure('NOT_FOUND',404,'本版本还没有这组对比。')
