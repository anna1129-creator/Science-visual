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
        answer: Answer = state["answer"]
        sources = sorted({doc.metadata["page"] for doc in state["docs"]})
        citations = verify(answer, pages)
        return {
            "answer": answer.answer,
            "citations": citations,
            "sources": sources,
            "grounded": bool(citations) and all(c["verified"] for c in citations),
        }

    retrieve = RunnablePassthrough.assign(docs=lambda state: retriever.invoke(state["question"]))
    generate = RunnablePassthrough.assign(
        answer=(lambda state: {"context": format_docs(state["docs"]), "question": state["question"]}) | PROMPT | structured_llm
    )
    return retrieve | generate | RunnableLambda(finish)


def chat_model(provider: str, model: str, api_key: str):
    """논문 읽기와 같은 공급자(anthropic · google)의 LangChain 채팅 모델. 답이 흔들리지 않게 temperature 0."""
    if provider == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(model=model, google_api_key=api_key, temperature=0)
    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic(model=model, api_key=api_key, temperature=0, max_tokens=2048)


def ask(store, pages: list[str], question: str, llm) -> dict:
    retriever = store.as_retriever(search_kwargs={"k": TOP_K})
    return build_chain(retriever, llm.with_structured_output(Answer), pages).invoke({"question": question})
