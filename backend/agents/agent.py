"""LangGraph end-to-end Research Agent.

Graph topology:
    START -> plan_queries -> web_search -> evaluate_research
                                  ^                |
                                  |--(search_more)-+
                                                   |
                                              (synthesize) -> synthesize_report -> END
"""

from __future__ import annotations

from typing import Any, Iterator, Literal, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph

from services.tools import SourceItem, resolve_llm, search_ddg


class ResearchState(TypedDict):
    topic: str
    provider: str
    api_key: str
    base_url: str
    model: str
    queries: list[str]
    search_results: list[SourceItem]
    iteration: int
    max_iterations: int
    needs_more_research: bool
    report: str
    provider_used: str


def plan_queries(state: ResearchState) -> dict[str, Any]:
    """Node 1: Break the research topic into focused web search queries."""
    topic = state["topic"].strip()
    llm, provider_used = resolve_llm(
        state.get("provider", "auto"),
        state.get("api_key", ""),
        state.get("base_url", ""),
        state.get("model", ""),
    )

    if llm is None:
        queries = [
            topic,
            f"{topic} overview key concepts",
            f"{topic} latest developments 2026",
        ]
        return {"queries": queries, "provider_used": provider_used, "iteration": 0}

    prompt = (
        "Generate exactly 3 concise, distinct web search queries to thoroughly research the topic below.\n"
        "Return ONLY the 3 queries, one per line, with no numbering or bullets.\n\n"
        f"Topic: {topic}"
    )
    response = llm.invoke(
        [
            SystemMessage(content="You are a research planner."),
            HumanMessage(content=prompt),
        ]
    )
    lines = [
        line.strip().lstrip("0123456789.-) ").strip()
        for line in str(response.content).splitlines()
        if line.strip()
    ]
    queries = lines[:3] if lines else [topic]
    return {"queries": queries, "provider_used": provider_used, "iteration": 0}


def web_search(state: ResearchState) -> dict[str, Any]:
    """Node 2: Execute web searches for planned queries and deduplicate results."""
    existing = list(state.get("search_results", []))
    seen_urls = {item["url"] for item in existing if item.get("url")}
    iteration = state.get("iteration", 0)

    queries_to_run = state.get("queries", [])
    if iteration > 0:
        queries_to_run = [f"{state['topic']} detailed analysis examples"]

    for q in queries_to_run:
        for item in search_ddg(q, max_results=3):
            url = item.get("url", "")
            if url and url not in seen_urls:
                seen_urls.add(url)
                existing.append(item)
            elif not url:
                existing.append(item)

    return {"search_results": existing, "iteration": iteration + 1}


def evaluate_research(state: ResearchState) -> dict[str, Any]:
    """Node 3: Decide whether we have enough sources or should run one more search pass."""
    valid_sources = [s for s in state.get("search_results", []) if s.get("url")]
    iteration = state.get("iteration", 1)
    max_iterations = state.get("max_iterations", 2)

    needs_more = len(valid_sources) < 3 and iteration < max_iterations
    return {"needs_more_research": needs_more}


def should_continue(state: ResearchState) -> Literal["search_more", "synthesize"]:
    """Conditional edge router after evaluate_research."""
    if state.get("needs_more_research"):
        return "search_more"
    return "synthesize"


def synthesize_report(state: ResearchState) -> dict[str, Any]:
    """Node 4: Synthesize collected search results into a cited Markdown report."""
    topic = state["topic"].strip()
    results = state.get("search_results", [])
    valid_sources = [s for s in results if s.get("url")]
    llm, provider_used = resolve_llm(
        state.get("provider", "auto"),
        state.get("api_key", ""),
        state.get("base_url", ""),
        state.get("model", ""),
    )

    if llm is None:
        if not valid_sources:
            report = (
                f"# Research Report: {topic}\n\n"
                "No live web results were retrieved. Please check your network connection or try another query."
            )
            return {"report": report, "provider_used": provider_used}

        bullets = "\n".join(
            f"- **{s['title']}** ([source]({s['url']})): {s['snippet']}"
            for s in valid_sources[:8]
        )
        report = (
            f"# Research Report: {topic}\n\n"
            "> *Generated in Demo Mode (live DuckDuckGo search without an LLM API key). "
            "Add `OPENAI_API_KEY` or `GOOGLE_API_KEY` for full AI synthesis.*\n\n"
            "## Key Findings from Web Search\n\n"
            f"{bullets}\n\n"
            "## Search Queries Used\n\n"
            + "\n".join(f"- `{q}`" for q in state.get("queries", []))
        )
        return {"report": report, "provider_used": provider_used}

    context_blocks = []
    for idx, src in enumerate(valid_sources[:10], start=1):
        context_blocks.append(
            f"[{idx}] {src['title']}\nURL: {src['url']}\nSnippet: {src['snippet']}"
        )
    context_text = "\n\n".join(context_blocks) or "No search results available."

    prompt = (
        f"Write a clear, well-structured Markdown research report on: **{topic}**.\n\n"
        "Use the numbered sources below. Cite facts inline using `[1]`, `[2]`, etc., "
        "and include:\n"
        "1. Executive Summary\n"
        "2. Key Findings\n"
        "3. Practical Takeaways\n"
        "4. Sources (numbered list with clickable markdown links)\n\n"
        f"Sources:\n{context_text}"
    )
    response = llm.invoke(
        [
            SystemMessage(content="You are an expert research analyst. Be accurate and concise."),
            HumanMessage(content=prompt),
        ]
    )
    return {"report": str(response.content), "provider_used": provider_used}


def build_research_graph():
    """Compile and return the LangGraph StateGraph for the research agent."""
    builder = StateGraph(ResearchState)
    builder.add_node("plan_queries", plan_queries)
    builder.add_node("web_search", web_search)
    builder.add_node("evaluate_research", evaluate_research)
    builder.add_node("synthesize_report", synthesize_report)

    builder.add_edge(START, "plan_queries")
    builder.add_edge("plan_queries", "web_search")
    builder.add_edge("web_search", "evaluate_research")
    builder.add_conditional_edges(
        "evaluate_research",
        should_continue,
        {
            "search_more": "web_search",
            "synthesize": "synthesize_report",
        },
    )
    builder.add_edge("synthesize_report", END)

    return builder.compile()


research_graph = build_research_graph()


def _initial_state(
    topic: str,
    provider: str = "auto",
    api_key: str = "",
    base_url: str = "",
    model: str = "",
    max_iterations: int = 2,
) -> ResearchState:
    return {
        "topic": topic,
        "provider": provider,
        "api_key": api_key,
        "base_url": base_url,
        "model": model,
        "queries": [],
        "search_results": [],
        "iteration": 0,
        "max_iterations": max_iterations,
        "needs_more_research": False,
        "report": "",
        "provider_used": "demo",
    }


def run_research(
    topic: str,
    provider: str = "auto",
    api_key: str = "",
    base_url: str = "",
    model: str = "",
) -> ResearchState:
    """Run the research agent synchronously and return final state."""
    return research_graph.invoke(_initial_state(topic, provider, api_key, base_url, model))


def stream_research(
    topic: str,
    provider: str = "auto",
    api_key: str = "",
    base_url: str = "",
    model: str = "",
) -> Iterator[dict[str, Any]]:
    """Stream node-by-node updates from the LangGraph execution."""
    initial = _initial_state(topic, provider, api_key, base_url, model)
    for event in research_graph.stream(initial, stream_mode="updates"):
        yield event
