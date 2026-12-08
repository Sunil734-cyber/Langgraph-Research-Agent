"""FastAPI routes for the LangGraph Research Agent."""

from __future__ import annotations

import json
import os
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from agents.agent import run_research, stream_research
from services.tools import DEFAULT_LOCAL_BASE_URL, detect_local_llm

router = APIRouter(prefix="/api", tags=["research"])


class ResearchRequest(BaseModel):
    topic: str = Field(..., min_length=2, max_length=500, description="Research topic or question")
    provider: str = Field(default="auto", description="auto | local | openai | google | demo")
    api_key: str = Field(default="", description="Optional per-request API key")
    base_url: str = Field(default=DEFAULT_LOCAL_BASE_URL, description="OpenAI-compatible base URL")
    model: str = Field(default="", description="Optional model override")


@router.get("/health")
def health() -> dict[str, Any]:
    local_model = detect_local_llm()
    return {
        "status": "ok",
        "local_model": local_model,
        "configured_providers": {
            "local": bool(local_model),
            "openai": bool(os.getenv("OPENAI_API_KEY")),
            "google": bool(os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")),
        },
    }


@router.post("/research")
def research_sync(req: ResearchRequest) -> dict[str, Any]:
    try:
        result = run_research(
            req.topic,
            provider=req.provider,
            api_key=req.api_key,
            base_url=req.base_url,
            model=req.model,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Research failed: {exc}") from exc

    return {
        "topic": result["topic"],
        "provider_used": result.get("provider_used", "demo"),
        "queries": result.get("queries", []),
        "sources": [s for s in result.get("search_results", []) if s.get("url")],
        "report": result.get("report", ""),
    }


@router.post("/research/stream")
def research_stream(req: ResearchRequest) -> StreamingResponse:
    def event_generator():
        try:
            for update in stream_research(
                req.topic,
                provider=req.provider,
                api_key=req.api_key,
                base_url=req.base_url,
                model=req.model,
            ):
                for node_name, node_output in update.items():
                    payload = {"type": "node_update", "node": node_name, "data": node_output}
                    yield f"data: {json.dumps(payload)}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")
