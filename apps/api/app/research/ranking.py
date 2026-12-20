"""Small-corpus BM25 + local feature vectors, RRF and passage-level reranking."""
from collections import Counter
from functools import lru_cache
from hashlib import blake2b
from heapq import nlargest
from math import log1p
import re

import numpy as np
from .exact import clean

# Concept features map frequent classroom paraphrases to shared vector coordinates.
# Keep these independent from the relevance judgments in content/evaluation.
CONCEPTS = (
    ('盗窃', '偷走', '偷拿', '窃取', '偷偷拿走', '扒窃', '偷东西'),
    ('诈骗', '受骗', '骗取', '被骗', '虚构事实', '上当'),
    ('手机', '电话', '移动终端'),
    ('地区', '地方', '各省', '省份', '当地'),
    ('数额', '金额', '价值', '多少钱', '门槛'),
    ('定性', '区分', '界定', '判断性质'),
)
WORDS = re.compile(r'[\u3400-\u9fff]+|[a-z0-9]+')
VECTOR_SIZE = 384


def tokens(value):
    terms = []
    for word in WORDS.findall(clean(value)):
        if word.isascii() or len(word) == 1:
            terms.append(word)
        else:
            terms.extend(word[i:i+2] for i in range(len(word)-1))
    return Counter(terms)


@lru_cache(maxsize=8192)
def coordinate(term):
    bits = int.from_bytes(blake2b(term.encode(), digest_size=4).digest(), 'big')
    return bits % VECTOR_SIZE, (1 if bits & (1 << 31) else -1)


def vector(value, terms):
    result = np.zeros(VECTOR_SIZE + len(CONCEPTS))
    for term, count in terms.items():
        index, sign = coordinate(term)
        result[index] += sign * log1p(count)
    for i, group in enumerate(CONCEPTS, VECTOR_SIZE):
        if any(alias in value for alias in group):
            result[i] = 3
    return result / (np.linalg.norm(result) or 1)


def hybrid(query, passages, limit):
    if not passages:
        return []
    # Long books introduce thousands of pages. Rank a bounded set of passages
    # before building the BM25 dictionaries and dense vectors.
    if len(passages) > 1000:
        normalized = clean(query)
        terms = list(tokens(query))[:48]
        aliases = {alias for group in CONCEPTS if any(a in normalized for a in group) for alias in group}

        def overlap(pair):
            doc, span = pair
            body = clean(span.text)
            score = sum(term in body for term in terms) + sum(alias in body for alias in aliases)
            if normalized in body:
                score += len(terms) + 1
            if normalized in clean(doc.entry.title + span.locator):
                score += len(terms) + 1
            return score

        passages = nlargest(384, passages, key=overlap)
    strings = [' '.join([doc.entry.title, *doc.entry.crime_names, span.locator, span.text])
               for doc, span in passages]
    terms = [tokens(value) for value in strings]
    query_terms = tokens(query)
    qvec = vector(query, query_terms)
    frequency = Counter(t for document in terms for t in document)
    lengths = [sum(document.values()) for document in terms]
    avg = sum(lengths) / len(lengths) or 1
    scores = []
    for value, document, length in zip(strings, terms, lengths):
        bm25 = 0.
        for token in query_terms.keys() & document.keys():
            df, tf = frequency[token], document[token]
            idf = log1p((len(terms) - df + .5) / (df + .5))
            bm25 += idf * tf * 2.2 / (tf + 1.2 * (.25 + .75 * length / avg))
        cosine = float(qvec @ vector(value, document))
        scores.append(dict(bm25=bm25, cosine=cosine))
    # Each retriever casts one vote per candidate; unmatched channels cast none.
    candidates = {}
    for channel, floor in [('bm25', 0), ('cosine', .18)]:
        order = sorted((i for i,s in enumerate(scores) if s[channel] > floor),
                       key=lambda i: (-scores[i][channel], passages[i][1].id))
        for rank, i in enumerate(order[:max(20,limit*3)], 1):
            candidates[i] = candidates.get(i, 0.) + 1/(60+rank)
    for i, fusion in candidates.items():
        doc, span = passages[i]
        body_terms = tokens(span.text)
        coverage = len(query_terms.keys() & body_terms.keys()) / max(len(query_terms), 1)
        scores[i].update(rrf=fusion, rerank=30*fusion + .28*coverage + .2*scores[i]['cosine'])
    ordered = sorted(candidates, key=lambda i: (-scores[i]['rerank'], passages[i][1].id))
    return [(passages[i], {k:round(v,6) for k,v in scores[i].items()}) for i in ordered[:limit]]
