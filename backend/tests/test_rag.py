"""논문에 묻기(RAG): 쪽 단위 조각 · 색인 저장 · 찾기 · 인용 대조. 진짜 모델 대신 단어 세기 임베딩과 가짜 답을 쓴다."""

import re

from langchain_core.embeddings import Embeddings
from langchain_core.runnables import RunnableLambda

from app.rag import index, qa
from tests.test_papers import make_pdf

VOCAB = ["helix", "pitch", "gold", "nanoparticle", "circular", "dichroism", "temperature", "solvent"]


class WordCount(Embeddings):
    """정해 둔 단어가 몇 번 나오는지로 만든 벡터. 같은 단어가 있는 조각이 가깝게 나온다."""

    def embed_documents(self, texts):
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text):
        words = re.findall(r"[a-z]+", text.lower())
        return [float(words.count(word)) + 0.01 for word in VOCAB]


SHA = "a" * 64
PAGE1 = "Gold nanoparticle helix assemblies were prepared.\nThe helix pitch was 64 nm in every sample."
PAGE2 = "Circular dichroism was measured at room temperature.\nThe solvent was water for all runs."


def fake_llm(answer: qa.Answer, seen: list):
    def reply(prompt_value):
        seen.append(prompt_value.to_string())
        return answer

    return RunnableLambda(reply)


def test_chunks_keep_page_numbers():
    chunks = index.split_pages(["a" * 3000, "", "short page"], "paper.pdf")
    assert {c.metadata["page"] for c in chunks} == {1, 3}
    assert all(len(c.page_content) <= index.CHUNK_SIZE for c in chunks)


def test_pdf_without_text_is_not_indexed():
    try:
        index.build(make_pdf([""]), "scan.pdf", WordCount())
    except ValueError as exc:
        assert str(exc) == "no_text"
    else:
        raise AssertionError("ValueError 가 나야 함")


def test_index_saves_and_loads(tmp_path):
    store, pages = index.build(make_pdf([PAGE1, PAGE2]), "paper.pdf", WordCount())
    index.save(store, tmp_path, SHA)
    again = index.load(tmp_path, SHA, WordCount())
    hit = again.similarity_search("helix pitch", k=1)[0]
    assert hit.metadata["page"] == 1 and len(pages) == 2
    assert index.load(tmp_path, "b" * 64, WordCount()) is None


def test_only_retrieved_chunks_reach_the_model_and_quotes_are_checked():
    store, pages = index.build(make_pdf([PAGE1, PAGE2]), "paper.pdf", WordCount())
    seen = []
    answer = qa.Answer(
        answer="The pitch was 64 nm.",
        citations=[
            qa.Citation(quote="The helix pitch was 64 nm in every sample.", page=2),
            qa.Citation(quote="The pitch was measured by SAXS.", page=1),
        ],
    )
    retriever = store.as_retriever(search_kwargs={"k": 1})
    result = qa.build_chain(retriever, fake_llm(answer, seen), pages).invoke({"question": "What was the helix pitch?"})

    assert "[p.1]" in seen[0] and "[p.2]" not in seen[0]
    assert result["sources"] == [1]
    assert result["citations"][0] == {"quote": "The helix pitch was 64 nm in every sample.", "page": 1, "verified": True}
    assert result["citations"][1]["verified"] is False
    assert result["grounded"] is False


def test_answer_without_citations_is_not_grounded():
    store, pages = index.build(make_pdf([PAGE1, PAGE2]), "paper.pdf", WordCount())
    answer = qa.Answer(answer="The excerpts do not say.", citations=[])
    result = qa.build_chain(store.as_retriever(), fake_llm(answer, []), pages).invoke({"question": "Who funded it?"})
    assert result["citations"] == [] and result["grounded"] is False
