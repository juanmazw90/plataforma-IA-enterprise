"""agent_layer.py — LangGraph agent for complex multi-step queries."""
import operator
from typing import Annotated, TypedDict

from langchain_core.messages import BaseMessage, HumanMessage, AIMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, StateGraph


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], operator.add]
    query: str
    rag_results: list[dict]
    needs_agent: bool
    step_count: int


llm = ChatOpenAI(model="gpt-4o-mini", temperature=0.1)
MAX_STEPS = 3


async def classify_complexity(state: AgentState) -> dict:
    """Decide if the query needs a simple RAG or a multi-step agent."""
    response = await llm.ainvoke([
        {"role": "system", "content": (
            "Classify the query complexity. Respond ONLY with 'simple' or 'complex'.\n"
            "Simple: direct factual questions answerable from one source.\n"
            "Complex: comparisons, multi-document synthesis, calculations, or step-by-step tasks."
        )},
        {"role": "user", "content": state["query"]},
    ])
    is_complex = "complex" in response.content.lower()
    return {"needs_agent": is_complex}


def route_by_complexity(state: AgentState) -> str:
    if state["needs_agent"] and state["step_count"] < MAX_STEPS:
        return "agent_step"
    return "simple_rag"


async def agent_step(state: AgentState) -> dict:
    """Multi-step reasoning agent with RAG tool access."""
    context = "\n".join(
        f"[{i+1}] {r['text'][:200]}..." for i, r in enumerate(state["rag_results"])
    )
    response = await llm.ainvoke([
        {"role": "system", "content": (
            "You are a research agent with access to retrieved documents.\n"
            "For complex queries, break down the analysis into steps.\n"
            "Always cite sources. If you need more information, say what you need."
        )},
        {"role": "user", "content": (
            f"Context:\n{context}\n\n"
            f"Query: {state['query']}\n\n"
            "Provide a thorough, step-by-step answer."
        )},
    ])
    return {
        "messages": [response],
        "step_count": state["step_count"] + 1,
    }


async def simple_rag(state: AgentState) -> dict:
    """Direct RAG response for simple queries."""
    context = "\n".join(
        f"[{i+1}] {r['text']}" for i, r in enumerate(state["rag_results"][:5])
    )
    response = await llm.ainvoke([
        {"role": "system", "content": "Answer using ONLY the context. Cite with [1], [2]."},
        {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {state['query']}"},
    ])
    return {"messages": [response]}


def build_agent_graph():
    graph = StateGraph(AgentState)
    graph.add_node("classify", classify_complexity)
    graph.add_node("agent_step", agent_step)
    graph.add_node("simple_rag", simple_rag)
    graph.set_entry_point("classify")
    graph.add_conditional_edges("classify", route_by_complexity)
    graph.add_edge("agent_step", END)
    graph.add_edge("simple_rag", END)
    return graph.compile()