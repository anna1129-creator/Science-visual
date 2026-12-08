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


# --- API: 색인 → 견적 → 승인 → 질문 ---

import pytest  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402

from tests.helpers import make_project  # noqa: E402
from tests.test_papers import _approve  # noqa: E402


class FakeChat:
    """with_structured_output(include_raw=True) 흉내: 정해 둔 답과 토큰 수."""

    def __init__(self, answer):
        self.answer, self.prompts = answer, []

    def with_structured_output(self, schema, include_raw=False):
        assert schema is qa.Answer and include_raw

        def reply(prompt_value):
            self.prompts.append(prompt_value.to_string())
            raw = AIMessage(content="", usage_metadata={"input_tokens": 900, "output_tokens": 120, "total_tokens": 1020})
            return {"raw": raw, "parsed": self.answer, "parsing_error": None}

        return RunnableLambda(reply)


async def _index(client):
    res = await client.post("/papers/rag/index", files={"file": ("paper.pdf", make_pdf([PAGE1, PAGE2]), "application/pdf")})
    assert res.status_code == 200, res.text
    return res.json()


async def _estimate_and_approve(client, project_id, sha, question):
    est = await client.post(f"/projects/{project_id}/papers/{sha}/ask/estimate", data={"question": question})
    assert est.status_code == 200, est.text
    job = est.json()["cost_job"]
    ok = await client.post(f"/costs/jobs/{job['id']}/approve", json={"spec_hash": job["spec_hash"]})
    assert ok.status_code == 200, ok.text
    return job["id"]


@pytest.mark.asyncio
async def test_ask_api_needs_approval_and_checks_quotes(client, app):
    app.state.rag_embeddings = WordCount()
    chat = FakeChat(qa.Answer(answer="64 nm", citations=[qa.Citation(quote="The helix pitch was 64 nm in every sample.", page=1)]))
    app.state.rag_chat_model = chat
    project = await make_project(client)
    await _approve(client, project["id"])
    info = await _index(client)
    assert info["pages"] == 2 and info["chunks"] >= 2

    question = "What was the helix pitch?"
    no_job = await client.post(f"/projects/{project['id']}/papers/{info['sha256']}/ask", data={"question": question})
    assert no_job.status_code != 200 and chat.prompts == []

    job_id = await _estimate_and_approve(client, project["id"], info["sha256"], question)
    res = await client.post(f"/projects/{project['id']}/papers/{info['sha256']}/ask", data={"question": question, "cost_job_id": job_id})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["answer"] == "64 nm" and body["grounded"] is True
    assert body["citations"][0]["verified"] is True and body["usage"] == {"input_tokens": 900, "output_tokens": 120}
    assert body["cost_job"]["job_status"] == "completed"
    assert "helix pitch" in chat.prompts[0]


@pytest.mark.asyncio
async def test_ask_api_without_index_or_question(client, app):
    app.state.rag_embeddings = WordCount()
    project = await make_project(client)
    missing = await client.post(f"/projects/{project['id']}/papers/{'c' * 64}/ask/estimate", data={"question": "x"})
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "paper_index_not_found"
    info = await _index(client)
    empty = await client.post(f"/projects/{project['id']}/papers/{info['sha256']}/ask/estimate", data={"question": "   "})
    assert empty.status_code == 422 and empty.json()["detail"]["code"] == "paper_question_empty"
    bad = await client.post(f"/projects/{project['id']}/papers/not-a-sha/ask/estimate", data={"question": "x"})
    assert bad.status_code == 404


# --- 참고문헌 빼기 · 키워드 섞기 · 평가 점수 ---

from app.rag import hybrid  # noqa: E402
from app.rag.evals import run as eval_run  # noqa: E402


def test_references_are_dropped_but_figure_captions_after_them_stay():
    pages = ["Intro text.\nREFERENCES\n(1) Someone 2004.\nFigure 6. Pd helicoids caption.", "(40) Another 2020."]
    body = index.body_pages(pages)
    assert "Someone" not in body[0] and "Intro text." in body[0] and "Figure 6. Pd helicoids caption." in body[0]
    assert body[1] == ""
    assert index.body_pages(["No refs here."]) == ["No refs here."]


def test_bm25_prefers_exact_numbers():
    docs = [index.Document(page_content="The yield was 82.7% for Pd."), index.Document(page_content="Pd growth on Au seeds.")]
    scores = hybrid.BM25(docs).scores("yield 82.7")
    assert scores[0] > scores[1] == 0


def test_hybrid_retriever_finds_keyword_match():
    store, _ = index.build(make_pdf([PAGE1, PAGE2]), "paper.pdf", WordCount())
    found = hybrid.HybridRetriever(store=store, k=1).invoke("solvent water")
    assert found[0].metadata["page"] == 2


def test_eval_scores():
    assert eval_run.score([1, 3, None, 6]) == {"hit@1": 0.25, "hit@3": 0.5, "hit@5": 0.5, "mrr": round((1 + 1 / 3 + 1 / 6) / 4, 3)}
    docs = [index.Document(page_content="a b"), index.Document(page_content="nanometer gaps (10-20 nm) kept")]
    assert eval_run.rank_of("nanometer gaps (10−20 nm)", docs) == 2
