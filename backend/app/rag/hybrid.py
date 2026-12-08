"""키워드(BM25) 검색과 벡터 검색을 섞는 검색기. 숫자 · 화학식 · 약어처럼 뜻보다 글자가 중요한 질문을 벡터가 놓칠 때를 보완한다.

두 검색의 순위를 RRF(Reciprocal Rank Fusion)로 합친다: 점수 = Σ 1 / (60 + 순위). 점수의 단위가 달라도 순위만 쓰므로 그대로 섞인다.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from langchain_core.vectorstores import InMemoryVectorStore

RRF_K = 60
WORD = re.compile(r"[0-9a-z가-힣]+(?:\.[0-9]+)?")


def tokens(text: str) -> list[str]:
    return WORD.findall(text.lower())


class BM25:
    def __init__(self, docs: list[Document], k1: float = 1.5, b: float = 0.75):
        self.docs, self.k1, self.b = docs, k1, b
        self.counts = [Counter(tokens(d.page_content)) for d in docs]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.average = sum(self.lengths) / max(len(docs), 1)
        df = Counter(word for c in self.counts for word in c)
        n = len(docs)
        self.idf = {word: math.log(1 + (n - f + 0.5) / (f + 0.5)) for word, f in df.items()}

    def scores(self, query: str) -> list[float]:
        words = tokens(query)
        out = []
        for count, length in zip(self.counts, self.lengths):
            score = 0.0
            for word in words:
                f = count.get(word, 0)
                if f:
                    score += self.idf[word] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * length / self.average))
            out.append(score)
        return out


class HybridRetriever(BaseRetriever):
    store: InMemoryVectorStore
    k: int = 5
    pool: int = 20

    def _documents(self) -> list[Document]:
        return [Document(page_content=row["text"], metadata=row["metadata"], id=key) for key, row in self.store.store.items()]

    def _get_relevant_documents(self, query: str, *, run_manager: CallbackManagerForRetrieverRun) -> list[Document]:
        docs = self._documents()
        fused: dict[str, float] = {}
        by_id = {d.id: d for d in docs}
        scores = BM25(docs).scores(query)
        keyword = [d.id for d, s in sorted(zip(docs, scores), key=lambda pair: -pair[1]) if s > 0][: self.pool]
        vector = [d.id for d in self.store.similarity_search(query, k=self.pool)]
        for ranking in (keyword, vector):
            for rank, key in enumerate(ranking, start=1):
                fused[key] = fused.get(key, 0.0) + 1 / (RRF_K + rank)
        return [by_id[key] for key in sorted(fused, key=lambda key: -fused[key])[: self.k]]
