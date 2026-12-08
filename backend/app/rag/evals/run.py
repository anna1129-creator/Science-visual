"""논문에 묻기 검색 평가. 모델 호출 없이(돈 안 듦) 찾기만 잰다.

    python -m app.rag.evals.run "C:/.../paper.pdf" [--sets helicoid] [--models minilm,mpnet,e5]

설정마다 영어 · 한국어 질문으로 hit@1 · hit@3 · hit@5 · MRR 을 재고, 결과를 evals/results/ 에 남긴다.
적중: 찾은 조각 안에 정답 문장 조각(evidence)이 있으면(띄어쓰기 · 대시 차이 무시).
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from langchain_core.vectorstores import InMemoryVectorStore

from app.papers import quotes
from app.rag import embed, index
from app.rag.hybrid import HybridRetriever

HERE = Path(__file__).parent
MODELS = {
    "minilm": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    "mpnet": "sentence-transformers/paraphrase-multilingual-mpnet-base-v2",
    "e5": "intfloat/multilingual-e5-large",
}
K = 5


def rank_of(evidence: str, docs) -> int | None:
    needle = quotes.normalize(evidence)
    for rank, doc in enumerate(docs, start=1):
        if needle in quotes.normalize(doc.page_content):
            return rank
    return None


def score(ranks: list[int | None]) -> dict:
    n = len(ranks)
    return {
        "hit@1": round(sum(1 for r in ranks if r and r <= 1) / n, 3),
        "hit@3": round(sum(1 for r in ranks if r and r <= 3) / n, 3),
        "hit@5": round(sum(1 for r in ranks if r and r <= 5) / n, 3),
        "mrr": round(sum(1 / r for r in ranks if r) / n, 3),
    }


def evaluate(pages: list[str], items: list[dict], embeddings, skip_references: bool, hybrid: bool) -> dict:
    store = InMemoryVectorStore(embeddings)
    store.add_documents(index.split_pages(pages, "eval.pdf", skip_references))
    retriever = HybridRetriever(store=store, k=K) if hybrid else store.as_retriever(search_kwargs={"k": K})
    out = {}
    for lang in ("en", "ko"):
        ranks = [rank_of(item["evidence"], retriever.invoke(item[lang])) for item in items]
        out[lang] = {**score(ranks), "ranks": ranks}
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("pdf")
    parser.add_argument("--sets", default="helicoid")
    parser.add_argument("--models", default="minilm")
    parser.add_argument("--cache", default=None, help="임베딩 모델을 받아 둘 폴더")
    args = parser.parse_args()

    data = json.loads((HERE / f"{args.sets}.json").read_text(encoding="utf-8"))
    pages = quotes.page_texts(Path(args.pdf).read_bytes())
    missing = [item["id"] for item in data["items"] if quotes.find_quote(item["evidence"], pages, None) is None]
    if missing:
        raise SystemExit(f"evidence not in the PDF: {missing}")

    runs = []
    for name in args.models.split(","):
        embeddings = embed.LocalEmbeddings(MODELS[name], cache_dir=args.cache)
        for skip_references, hybrid in ((False, False), (True, False), (True, True)):
            started = time.perf_counter()
            result = evaluate(pages, data["items"], embeddings, skip_references, hybrid)
            label = f"{name}{' -refs' if skip_references else ''}{' +bm25' if hybrid else ''}"
            runs.append({"setup": label, "model": MODELS[name], "skip_references": skip_references, "hybrid": hybrid,
                         "seconds": round(time.perf_counter() - started, 1), **result})
            print(f"{label:22} en hit@1 {result['en']['hit@1']:.2f} hit@5 {result['en']['hit@5']:.2f} mrr {result['en']['mrr']:.2f}"
                  f" | ko hit@1 {result['ko']['hit@1']:.2f} hit@5 {result['ko']['hit@5']:.2f} mrr {result['ko']['mrr']:.2f}", flush=True)

    out = HERE / "results" / f"{args.sets}_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps({"paper": data["paper"], "k": K, "chunk_size": index.CHUNK_SIZE, "runs": runs}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print("saved", out)


if __name__ == "__main__":
    main()
