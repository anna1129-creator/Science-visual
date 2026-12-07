"""논문 PDF → 쪽마다 글자 → 겹치게 자른 조각(쪽 번호 표시) → 벡터 색인. 색인은 논문 보관함 폴더에 파일로 남긴다."""

from __future__ import annotations

from pathlib import Path

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.vectorstores import InMemoryVectorStore
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.papers import library, quotes

CHUNK_SIZE = 1200
CHUNK_OVERLAP = 150
INDEX_FILE = "rag_index.json"


def split_pages(pages: list[str], paper: str) -> list[Document]:
    """쪽 경계를 넘지 않게 자른다. 조각마다 논문 · 쪽(1부터) · 쪽 안 순번을 붙여 답의 근거 쪽을 알 수 있게."""
    splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    chunks = []
    for number, text in enumerate(pages, start=1):
        for order, piece in enumerate(splitter.split_text(text)):
            chunks.append(Document(page_content=piece, metadata={"paper": paper, "page": number, "chunk": order}))
    return chunks


def build(pdf: bytes, paper: str, embeddings: Embeddings) -> tuple[InMemoryVectorStore, list[str]]:
    """(색인, 쪽마다 글자). 글자가 하나도 없는 PDF(스캔본)는 ValueError."""
    pages = quotes.page_texts(pdf)
    chunks = split_pages(pages, paper)
    if not chunks:
        raise ValueError("no_text")
    store = InMemoryVectorStore(embeddings)
    store.add_documents(chunks)
    return store, pages


def index_path(storage_dir: Path, sha256: str) -> Path:
    return library.folder(storage_dir, sha256) / INDEX_FILE


def save(store: InMemoryVectorStore, storage_dir: Path, sha256: str) -> Path:
    path = index_path(storage_dir, sha256)
    path.parent.mkdir(parents=True, exist_ok=True)
    store.dump(str(path))
    return path


def load(storage_dir: Path, sha256: str, embeddings: Embeddings) -> InMemoryVectorStore | None:
    path = index_path(storage_dir, sha256)
    return InMemoryVectorStore.load(str(path), embeddings) if path.is_file() else None
