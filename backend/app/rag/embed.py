"""문장을 벡터로 바꾸는 모델. 논문 글자를 밖으로 보내지 않으려고 내 컴퓨터에서 돌리는 fastembed 를 쓴다.

질문은 한국어, 논문은 영어인 경우가 많아 다국어 모델을 기본으로 한다. 처음 쓸 때 모델 파일(약 220MB)을 내려받는다.
"""

from __future__ import annotations

from langchain_core.embeddings import Embeddings

DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


class LocalEmbeddings(Embeddings):
    def __init__(self, model_name: str = DEFAULT_MODEL, cache_dir: str | None = None):
        self.model_name = model_name
        self.cache_dir = cache_dir
        self._model = None

    def _load(self):
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(model_name=self.model_name, cache_dir=self.cache_dir)
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._load().embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]
