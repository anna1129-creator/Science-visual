"""문장을 벡터로 바꾸는 모델. 논문 글자를 밖으로 보내지 않으려고 내 컴퓨터에서 돌리는 fastembed 를 쓴다.

질문은 한국어, 논문은 영어인 경우가 많아 다국어 모델을 기본으로 한다. 처음 쓸 때 모델 파일(약 1GB)을 내려받는다.
모델은 검색 평가(evals/, 2026-12-08)로 골랐다: 키워드 섞기 기준 MRR 영어 · 한국어
MiniLM(0.2GB) 0.75 · 0.34, mpnet(1GB) 0.76 · 0.43, e5-large(2.2GB) 0.74 · 0.33 → 한국어 질문이 가장 나은 mpnet.
"""

from __future__ import annotations

from langchain_core.embeddings import Embeddings

DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-mpnet-base-v2"


class LocalEmbeddings(Embeddings):
    def __init__(self, model_name: str = DEFAULT_MODEL, cache_dir: str | None = None):
        self.model_name = model_name
        self.cache_dir = cache_dir
        self._model = None
        # e5 계열은 질문과 문서 앞에 표시를 붙여야 제 성능이 난다
        e5 = "e5" in model_name.lower()
        self.query_prefix, self.doc_prefix = ("query: ", "passage: ") if e5 else ("", "")

    def _load(self):
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(model_name=self.model_name, cache_dir=self.cache_dir)
        return self._model

    def _embed(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._load().embed(texts)]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed([self.doc_prefix + t for t in texts])

    def embed_query(self, text: str) -> list[float]:
        return self._embed([self.query_prefix + text])[0]
