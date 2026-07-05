"""FastAPI application exposing the research agent API."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse

from . import tools
from .agent import run_agent, run_agent_stream
from .llm import OllamaClient
from .schemas import (
    ChatRequest,
    ChatResponse,
    HealthResponse,
    ToolSchema,
    ToolsResponse,
)
from .settings import get_settings
from .tracing import Trace, get_trace, init_db

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="linqalpha-style-mcp-agent",
    description="An MCP-style financial research agent over public APIs.",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    settings = get_settings()
    available = await OllamaClient().available()
    return HealthResponse(
        status="ok",
        ollama_model=settings.ollama_model,
        ollama_available=available,
    )


@app.get("/tools", response_model=ToolsResponse)
async def list_tools() -> ToolsResponse:
    return ToolsResponse(
        tools=[ToolSchema(**schema) for schema in tools.TOOL_SCHEMAS]
    )


@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
    trace = Trace(req.question)
    memo, validation = await run_agent(req.question, trace)
    answer = memo.to_markdown()
    trace.finish(answer, validation.model_dump())
    return ChatResponse(
        trace_id=trace.trace_id, answer=answer, validation=validation
    )


@app.post("/chat/stream")
async def chat_stream(req: ChatRequest) -> StreamingResponse:
    trace = Trace(req.question)
    return StreamingResponse(
        run_agent_stream(req.question, trace),
        media_type="text/event-stream",
    )


@app.get("/traces/{trace_id}")
async def read_trace(trace_id: str) -> dict:
    trace = get_trace(trace_id)
    if trace is None:
        raise HTTPException(status_code=404, detail="Trace not found")
    return trace
