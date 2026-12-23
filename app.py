"""Liwanag: a LangChain tool-calling chatbot using Gemini, served as a web app.

Run with:  python app.py   then open http://127.0.0.1:8000
"""
from __future__ import annotations

import json
import logging
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, Field

import config
from guardrails import check_input
from prompts import SYSTEM_PROMPT, MEMORY_TEMPLATE
from tools import TOOLS, TOOL_BY_NAME, CURRENT_SESSION

log = logging.getLogger("liwanag")


# ---------- agent ----------
@dataclass
class Session:
    id: str
    messages: list = field(default_factory=list)   # user/assistant turns (conversation memory)
    profile: dict = field(default_factory=dict)    # remembered facts (user preferences, city, bill...)


def build_system_prompt(session: Session) -> str:
    if not session.profile:
        return SYSTEM_PROMPT
    lines = "\n".join(f"- {k}: {v}" for k, v in session.profile.items())
    return SYSTEM_PROMPT + MEMORY_TEMPLATE.format(profile=lines)


def _message_text(content: Any) -> str:
    """Gemini may return a string or a list of content blocks."""
    if isinstance(content, list):
        content = "\n".join(b if isinstance(b, str) else str(b.get("text", ""))
                            for b in content if isinstance(b, str) or b.get("type") == "text")
    return str(content or "").strip()


def make_model():
    model = ChatGoogleGenerativeAI(model=config.MODEL_ID, google_api_key=config.GEMINI_API_KEY,
                                   temperature=0.3, max_retries=1)
    return model.bind_tools(TOOLS)


def run_tool(name: str, arguments: dict, session: Session) -> str:
    selected = TOOL_BY_NAME.get(name)
    if selected is None:
        return json.dumps({"error": f"Unknown tool: {name}"})
    token = CURRENT_SESSION.set(session)
    try:
        return str(selected.invoke(arguments))
    except Exception as exc:  # tools must never crash the chat
        log.warning("tool failure in %s: %s", name, exc)
        return json.dumps({"error": f"Tool failed: {type(exc).__name__}"})
    finally:
        CURRENT_SESSION.reset(token)


def run_turn(session: Session, user_text: str, model: Any = None) -> dict:
    allowed, blocked_reply, reason = check_input(user_text)
    if not allowed:
        return {"reply": blocked_reply, "trace": [{"type": "guardrail", "reason": reason}], "profile": session.profile}

    trace = []
    try:
        model = model or make_model()
        history = session.messages[-config.MAX_HISTORY_MESSAGES:]
        messages = [SystemMessage(content=build_system_prompt(session)), *history, HumanMessage(content=user_text)]
        for _ in range(config.MAX_TOOL_ROUNDS):
            response = model.invoke(messages)
            if not response.tool_calls:
                reply = _message_text(response.content) or "Sorry, I couldn't come up with an answer. Could you rephrase?"
                break
            # Keep the model's own message: it carries the data Gemini needs back with tool results.
            messages.append(response)
            for call in response.tool_calls:
                result = run_tool(call["name"], call["args"], session)
                trace.append({"type": "tool", "name": call["name"], "arguments": json.dumps(call["args"]),
                              "ok": '"error"' not in result})
                messages.append(ToolMessage(content=result[:6000], tool_call_id=call["id"], name=call["name"]))
        else:
            reply = "I used several tools but couldn't finish. Could you try a simpler or more specific question?"
    except Exception as exc:
        log.exception("LLM failure")
        return {"reply": "Sorry, I'm having trouble reaching my AI model right now. Please try again in a moment.",
                "trace": trace + [{"type": "error", "detail": type(exc).__name__}], "profile": session.profile}

    session.messages += [HumanMessage(content=user_text), AIMessage(content=reply)]
    session.messages = session.messages[-config.MAX_HISTORY_MESSAGES * 2:]
    return {"reply": reply, "trace": trace, "profile": session.profile}


# ---------- web app ----------
app = FastAPI(title="Liwanag - SDG 7 Home Energy Guide")
STATIC = config.BASE_DIR / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")
SESSIONS: dict[str, Session] = {}
MAX_SESSIONS = 500
RATE_LIMIT = 20  # chat messages per minute per visitor
RECENT: dict[str, list[float]] = {}


def too_many(visitor: str) -> bool:
    now = time.monotonic()
    hits = [t for t in RECENT.get(visitor, []) if now - t < 60]
    limited = len(hits) >= RATE_LIMIT
    if not limited:
        hits.append(now)
    RECENT[visitor] = hits
    return limited


class ChatIn(BaseModel):
    session_id: str = Field(default="", max_length=64)
    message: str = Field(min_length=1, max_length=5000)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/health")
def health():
    return {"status": "ok", "llm_configured": bool(config.GEMINI_API_KEY)}


@app.post("/api/chat")
def chat(body: ChatIn, request: Request):
    if too_many(request.client.host if request.client else "unknown"):
        raise HTTPException(429, "Too many messages. Please wait a minute.")
    sid = body.session_id or str(uuid.uuid4())
    if sid not in SESSIONS:
        if len(SESSIONS) >= MAX_SESSIONS:
            SESSIONS.pop(next(iter(SESSIONS)))
        SESSIONS[sid] = Session(id=sid)
    if not config.GEMINI_API_KEY:
        return {"session_id": sid, "reply": "Liwanag isn't connected to an AI model yet (GEMINI_API_KEY is not set in .env).", "trace": []}
    result = run_turn(SESSIONS[sid], body.message.strip())
    return {"session_id": sid, **result}


class ResetIn(BaseModel):
    session_id: str = Field(default="", max_length=64)


@app.post("/api/reset")
def reset(body: ResetIn):
    SESSIONS.pop(body.session_id, None)
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("PORT", "8000")))
