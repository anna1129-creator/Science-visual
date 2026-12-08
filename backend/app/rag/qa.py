"""논문 질의응답 체인(LCEL): 질문 → 조각 찾기 → 근거만 넣은 프롬프트 → 구조화된 답 → 인용을 원문과 대조.

모델이 만든 인용은 믿지 않는다. 인용 문장이 PDF 원문에 있어야 verified, 쪽 번호도 원문에서 찾은 쪽으로 고친다.
"""

from __future__ import annotations

from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda, RunnablePassthrough
from pydantic import BaseModel, Field

from app.papers import quotes

TOP_K = 5

SYSTEM = (
    "You answer questions about one scientific paper using ONLY the excerpts given. "
    "Each excerpt starts with its page as [p.N]. "
    "For every claim, copy a supporting sentence word for word from an excerpt into citations, with its page. "
    "If the excerpts do not contain the answer, say so in the answer and return no citations. "
    "Answer in the language of the question."
)

PROMPT = ChatPromptTemplate.from_messages([("system", SYSTEM), ("human", "Excerpts:\n{context}\n\nQuestion: {question}")])


class Unparsed(Exception):
    """모델이 정한 모양(Answer)으로 답하지 않음. args[0] 은 그때까지 쓴 토큰."""


class Citation(BaseModel):
    quote: str = Field(description="A sentence copied exactly from an excerpt")
    page: int = Field(description="Page number of the excerpt")


class Answer(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)


def format_docs(docs: list[Document]) -> str:
    return "\n\n".join(f"[p.{doc.metadata['page']}] {doc.page_content}" for doc in docs)


def verify(answer: Answer, pages: list[str]) -> list[dict]:
    """인용마다 원문에서 찾은 쪽. 없으면 verified False · page 는 모델이 말한 쪽 그대로."""
    checked = []
    for citation in answer.citations:
        found = quotes.find_quote(citation.quote, pages, citation.page)
        checked.append({"quote": citation.quote, "page": found or citation.page, "verified": found is not None})
    return checked


def build_chain(retriever: Runnable, structured_llm: Runnable, pages: list[str]) -> Runnable:
    """structured_llm 은 프롬프트를 받아 Answer 를 돌려주는 것(model.with_structured_output(Answer)). 시험에서는 가짜로 바꾼다."""

    def finish(state: dict) -> dict:
        answer, usage = state["answer"], {}
        if isinstance(answer, dict):  # with_structured_output(include_raw=True): 토큰 수를 원문 응답에서 꺼낸다
            usage = dict(getattr(answer.get("raw"), "usage_metadata", None) or {})
            if answer.get("parsed") is None:
                raise Unparsed(usage)
            answer = answer["parsed"]
        sources = sorted({doc.metadata["page"] for doc in state["docs"]})
        citations = verify(answer, pages)
        return {
            "answer": answer.answer,
            "citations": citations,
            "sources": sources,
            "grounded": bool(citations) and all(c["verified"] for c in citations),
            "usage": {"input_tokens": int(usage.get("input_tokens") or 0), "output_tokens": int(usage.get("output_tokens") or 0)},
        }

    retrieve = RunnablePassthrough.assign(docs=lambda state: retriever.invoke(state["question"]))
    generate = RunnablePassthrough.assign(
        answer=(lambda state: {"context": format_docs(state["docs"]), "question": state["question"]}) | PROMPT | structured_llm
    )
    return retrieve | generate | RunnableLambda(finish)


MAX_OUTPUT_TOKENS = 2048


def chat_model(provider: str, model: str):
    """논문 읽기와 같은 공급자(anthropic · google)의 LangChain 채팅 모델. 키는 환경변수에서. 답이 흔들리지 않게 temperature 0."""
    if provider == "google":
        import os

        from langchain_google_genai import ChatGoogleGenerativeAI

        key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        return ChatGoogleGenerativeAI(model=model, google_api_key=key, temperature=0, max_output_tokens=MAX_OUTPUT_TOKENS)
    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic(model=model, temperature=0, max_tokens=MAX_OUTPUT_TOKENS)


def retriever(store):
    """키워드(BM25) + 벡터 순위를 섞어 찾는다. 검색 평가(evals/)에서 벡터만 쓸 때보다 영어 질문 1위 적중이 0.25 → 0.67."""
    from app.rag.hybrid import HybridRetriever

    return HybridRetriever(store=store, k=TOP_K)


def prompt_text(store, question: str) -> str:
    """모델에 실제로 갈 글(견적용): 같은 질문이면 같은 조각이 찾아진다."""
    docs = retriever(store).invoke(question)
    return PROMPT.format(context=format_docs(docs), question=question)


def ask(store, pages: list[str], question: str, llm) -> dict:
    return build_chain(retriever(store), llm.with_structured_output(Answer, include_raw=True), pages).invoke({"question": question})
