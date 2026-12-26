import math
import re
from collections import Counter
from .validation import ValidationError, integer
STOPWORDS = set('a an and are as at be by for from in is it of on or that the this to was with'.split())

def tokens(text):
    return [word for word in re.findall('\\b\\w\\w+\\b', text.lower()) if word not in STOPWORDS]

def search(data):
    documents = data.get('documents')
    query = data.get('query')
    if not isinstance(documents, str) or len(documents.encode('utf-8')) > 200000:
        raise ValidationError('Documents must be text of at most 200 KB')
    if not isinstance(query, str) or not query.strip() or len(query) > 500:
        raise ValidationError('Enter a query of 1–500 characters')
    docs = [doc.strip() for doc in re.split('\\n\\s*---\\s*\\n', documents) if doc.strip()]
    if not 2 <= len(docs) <= 100:
        raise ValidationError('Provide 2–100 documents separated by a line containing ---')
    algorithm = data.get('algorithm', 'tfidf')
    if algorithm not in ('tfidf', 'bm25'):
        raise ValidationError('algorithm must be tfidf or bm25')
    top_k = integer(data, 'top_k', 1, 20) if 'top_k' in data else 10
    counts = [Counter(tokens(doc)) for doc in docs]
    df = Counter((term for count in counts for term in count))
    if not df:
        raise ValidationError('Documents contain no searchable terms')
    idf = {term: math.log((1 + len(docs)) / (1 + freq)) + 1 for term, freq in df.items()}

    def vector(count):
        raw = {term: (1 + math.log(freq)) * idf[term] for term, freq in count.items() if term in idf}
        norm = math.sqrt(sum((v * v for v in raw.values()))) or 1
        return {term: v / norm for term, v in raw.items()}
    q = vector(Counter(tokens(query)))
    results = []
    average_length = sum((sum(c.values()) for c in counts)) / len(docs) or 1
    for index, count in enumerate(counts):
        vec = vector(count)
        contributions = sorted(((term, qv * vec.get(term, 0)) for term, qv in q.items() if term in vec), key=lambda x: -x[1])
        score = sum((value for _, value in contributions))
        if score > 0:
            length = sum(count.values())
            bm25_terms = {term: math.log(1 + (len(docs) - df[term] + 0.5) / (df[term] + 0.5)) * (count[term] * 2.5) / (count[term] + 1.5 * (0.25 + 0.75 * length / average_length)) for term in q if count[term]}
            bm25 = sum(bm25_terms.values())
            explained = [{'term': term, 'contribution': bm25_terms[term] if algorithm == 'bm25' else value, 'tfidf_contribution': value, 'bm25_contribution': bm25_terms[term], 'term_frequency': count[term], 'document_frequency': df[term]} for term, value in contributions]
            explained.sort(key=lambda item: (-item['contribution'], item['term']))
            results.append({'document': index + 1, 'score': bm25 if algorithm == 'bm25' else min(1.0, score), 'tfidf_score': min(1.0, score), 'bm25_score': bm25, 'excerpt': docs[index][:600], 'matched_terms': explained})
    results.sort(key=lambda r: (-r['score'], r['document']))
    return {'documents': len(docs), 'vocabulary': len(idf), 'query_terms': list(q), 'unseen_terms': sorted(set(tokens(query)) - set(idf)), 'results': results[:top_k], 'algorithm': algorithm, 'top_k': top_k, 'capabilities': {'tables': [{'title': 'Ranking comparison', 'headers': ['Document', 'TF-IDF cosine', 'BM25 score'], 'rows': [[r['document'], round(r['tfidf_score'], 5), round(r['bm25_score'], 5)] for r in results[:top_k]]}], 'notes': ['BM25 uses k1=1.5, b=0.75 and unique query terms. Scores are unbounded ranking values, not probabilities. Matched-term contributions explain the selected ranking algorithm; the report also preserves both contribution values and term/document frequencies. Display rounding may prevent badge totals from matching the rounded score exactly.']}, 'method': 'BM25 lexical ranking' if algorithm == 'bm25' else 'TF-IDF cosine similarity (lexical baseline, not neural semantic embeddings)'}
