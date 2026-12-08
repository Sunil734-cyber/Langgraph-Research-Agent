"""LLM provider resolution and web search tools for the Research Agent."""

from __future__ import annotations

import os
from typing import Any, TypedDict

import httpx
from ddgs import DDGS

DEFAULT_LOCAL_BASE_URL = "http://localhost:1235/v1"


class SourceItem(TypedDict):
    query: str
    title: str
    url: str
    snippet: str


def detect_local_llm(base_url: str = "") -> str | None:
    """Return the first loaded model ID if the local OpenAI-compatible server is reachable."""
    url = (base_url or os.getenv("LOCAL_LLM_BASE_URL") or DEFAULT_LOCAL_BASE_URL).rstrip("/")
    try:
        resp = httpx.get(f"{url}/models", timeout=1.5)
        if resp.status_code == 200:
            data = resp.json()
            models = data.get("data") or []
            if models and isinstance(models[0], dict) and models[0].get("id"):
                return str(models[0]["id"])
            return "local-model"
    except Exception:
        return None
    return None


def resolve_llm(
    provider: str = "auto",
    api_key: str = "",
    base_url: str = "",
    model: str = "",
) -> tuple[Any, str]:
    """Return (llm_instance_or_None, resolved_provider_name)."""
    pref = (provider or "auto").lower().strip()
    resolved_base_url = (base_url or os.getenv("LOCAL_LLM_BASE_URL") or DEFAULT_LOCAL_BASE_URL).rstrip("/")
    openai_key = api_key if pref == "openai" and api_key else os.getenv("OPENAI_API_KEY", "")
    google_key = (
        api_key
        if pref == "google" and api_key
        else os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY", "")
    )

    if pref == "demo":
        return None, "demo"

    if pref == "local":
        from langchain_openai import ChatOpenAI

        resolved_model = model or os.getenv("LOCAL_LLM_MODEL") or detect_local_llm(resolved_base_url) or "local-model"
        return (
            ChatOpenAI(
                model=resolved_model,
                base_url=resolved_base_url,
                api_key=api_key or "not-needed",
                temperature=0.2,
            ),
            f"local ({resolved_model})",
        )

    if pref == "auto":
        detected_model = detect_local_llm(resolved_base_url)
        if detected_model:
            from langchain_openai import ChatOpenAI

            resolved_model = model or os.getenv("LOCAL_LLM_MODEL") or detected_model
            return (
                ChatOpenAI(
                    model=resolved_model,
                    base_url=resolved_base_url,
                    api_key=api_key or "not-needed",
                    temperature=0.2,
                ),
                f"local ({resolved_model})",
            )

    if pref in ("openai", "auto") and openai_key:
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(model=model or "gpt-4o-mini", temperature=0.2, api_key=openai_key), "openai"

    if pref in ("google", "auto") and google_key:
        from langchain_google_genai import ChatGoogleGenerativeAI

        return (
            ChatGoogleGenerativeAI(
                model=model or "gemini-2.5-flash",
                temperature=0.2,
                google_api_key=google_key,
            ),
            "google",
        )

    if pref == "auto":
        return None, "demo"

    raise ValueError(
        f"No API key found for provider '{pref}'. Set it in backend/.env, pass it in the UI, or choose 'local'/'demo'."
    )


def search_ddg(query: str, max_results: int = 4) -> list[SourceItem]:
    """Run a DuckDuckGo text search and return normalized source items."""
    items: list[SourceItem] = []
    try:
        with DDGS() as ddgs:
            results = ddgs.text(query, max_results=max_results)
            for row in results or []:
                url = row.get("href") or row.get("link") or ""
                title = row.get("title") or url or "Untitled"
                snippet = row.get("body") or row.get("snippet") or ""
                if url:
                    items.append(
                        {
                            "query": query,
                            "title": title.strip(),
                            "url": url.strip(),
                            "snippet": snippet.strip(),
                        }
                    )
    except Exception as exc:
        items.append(
            {
                "query": query,
                "title": "Search error",
                "url": "",
                "snippet": f"DuckDuckGo search failed for '{query}': {exc}",
            }
        )
    return items
