from __future__ import annotations

import logging
import os
import sqlite3
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

# 支持直接运行本文件（python src/memory_agent/web.py）：
# 把 src 目录加入 sys.path，保证 memory_agent 包可被正常导入。
_SRC_DIR = Path(__file__).resolve().parents[1]
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))
_PROJECT_ROOT = _SRC_DIR.parent
# 直接运行脚本时把工作目录切到项目根目录，保证 .memory_agent 等相对路径一致
if __name__ == "__main__":
    os.chdir(_PROJECT_ROOT)
    # Windows 下输出重定向时默认 GBK，切到 UTF-8 避免日志中文乱码
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8")

logger = logging.getLogger("memory_agent.web")

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from .agent import MemoryAgent


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    user_id: str = Field(default="学员", min_length=1, max_length=80)
    thread_id: str = Field(default="课堂演示", min_length=1, max_length=120)
    project_id: str | None = Field(default=None, max_length=120)


class SessionRequest(BaseModel):
    user_id: str = Field(default="学员", min_length=1, max_length=80)
    thread_id: str = Field(min_length=1, max_length=120)


class MemoryAgentWeb:
    def __init__(self) -> None:
        # 显式读取项目根目录下的 .env，不依赖启动时的工作目录
        load_dotenv(_PROJECT_ROOT / ".env")
        self.agent: "MemoryAgent | None" = None
        self.checkpointer: Any | None = None
        # 全局单例 agent 被多线程请求共享，用同一把可重入锁串行化对 agent/Mem0/Qdrant
        # 的访问，避免并发读写同一 SQLite/Mem0 实例造成竞争。
        self._agent_lock = threading.RLock()
        self.data_dir = Path(".memory_agent")
        self.data_dir.mkdir(exist_ok=True)
        self.sessions = sqlite3.connect(self.data_dir / "web-sessions.sqlite", check_same_thread=False)
        self.sessions.row_factory = sqlite3.Row
        self.sessions.execute(
            """CREATE TABLE IF NOT EXISTS web_sessions (
                user_id TEXT NOT NULL,
                thread_id TEXT NOT NULL,
                title TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (user_id, thread_id)
            )"""
        )
        # 用户可见的完整对话记录，与 Agent 的压缩工作状态解耦。
        # 压缩（SummarizationMiddleware）只改 checkpoint 里的 state["messages"]，
        # 不影响这里；前端永远展示这份原始历史，摘要消息也不会冒充成用户气泡。
        self.sessions.execute(
            """CREATE TABLE IF NOT EXISTS web_messages (
                user_id TEXT NOT NULL,
                thread_id TEXT NOT NULL,
                seq INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                PRIMARY KEY (user_id, thread_id, seq)
            )"""
        )

    def get_agent(self) -> "MemoryAgent":
        with self._agent_lock:
            if self.agent is None:
                # 绝对导入：既支持包方式运行，也支持直接执行 web.py
                from memory_agent.agent import MemoryAgent
                from langgraph.checkpoint.sqlite import SqliteSaver

                connection = sqlite3.connect(self.data_dir / "checkpoints.sqlite", check_same_thread=False)
                checkpointer = SqliteSaver(connection)
                checkpointer.setup()
                self.checkpointer = checkpointer
                self.agent = MemoryAgent(checkpointer=checkpointer)
            return self.agent

    def record_session(self, user_id: str, thread_id: str, first_message: str) -> None:
        title = first_message.strip().replace("\n", " ")[:24] or "新对话"
        self.sessions.execute(
            """INSERT INTO web_sessions (user_id, thread_id, title, updated_at) VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, thread_id) DO UPDATE SET
                title=CASE WHEN web_sessions.title='新对话' THEN excluded.title ELSE web_sessions.title END,
                updated_at=excluded.updated_at""",
            (user_id, thread_id, title, datetime.now(timezone.utc).isoformat()),
        )
        self.sessions.commit()

    def list_sessions(self, user_id: str) -> list[dict[str, str]]:
        rows = self.sessions.execute(
            "SELECT thread_id, title, updated_at FROM web_sessions WHERE user_id=? ORDER BY updated_at DESC",
            (user_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def _append_message(self, user_id: str, thread_id: str, role: str, content: str) -> None:
        """把一条用户可见的对话消息按 seq 递增写入，供前端完整回放。"""

        row = self.sessions.execute(
            "SELECT COALESCE(MAX(seq), 0) + 1 AS next FROM web_messages WHERE user_id=? AND thread_id=?",
            (user_id, thread_id),
        ).fetchone()
        seq = int(row["next"])
        self.sessions.execute(
            "INSERT INTO web_messages (user_id, thread_id, seq, role, content) VALUES (?,?,?,?,?)",
            (user_id, thread_id, seq, role, content),
        )
        self.sessions.commit()

    def session_messages(self, user_id: str, thread_id: str) -> list[dict[str, str]]:
        # 从 web_messages 表读取完整历史，而不是 checkpoint 里被压缩过的 state。
        # 压缩只影响模型每次看到多少上下文，不再截断或改写用户看到的前端记录。
        rows = self.sessions.execute(
            "SELECT role, content FROM web_messages WHERE user_id=? AND thread_id=? ORDER BY seq",
            (user_id, thread_id),
        ).fetchall()
        return [dict(row) for row in rows]

    def delete_session(self, user_id: str, thread_id: str) -> None:
        row = self.sessions.execute(
            "SELECT 1 FROM web_sessions WHERE user_id=? AND thread_id=?",
            (user_id, thread_id),
        ).fetchone()
        if row is None:
            raise LookupError("未找到属于当前用户的对话")
        self.sessions.execute("DELETE FROM web_sessions WHERE user_id=? AND thread_id=?", (user_id, thread_id))
        self.sessions.execute("DELETE FROM web_messages WHERE user_id=? AND thread_id=?", (user_id, thread_id))
        self.sessions.commit()
        with self._agent_lock:
            self.get_agent()
            if self.checkpointer is not None:
                self.checkpointer.delete_thread(thread_id)


runtime = MemoryAgentWeb()
app = FastAPI(title="Memory Agent Lab", docs_url="/api/docs")
STATIC = Path(__file__).parent / "web"
WEB_VERSION = "sessions-2"


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": WEB_VERSION}


@app.post("/api/chat")
def chat(request: ChatRequest) -> dict[str, Any]:
    message_preview = request.message.strip().replace("\n", " ")[:40]
    logger.info("收到对话: user=%s thread=%s project=%s | 内容: %s", request.user_id, request.thread_id, request.project_id, message_preview)
    started = time.monotonic()
    # 先落用户消息，再走 Agent。即便本轮失败，用户输入也已留存。
    runtime._append_message(request.user_id, request.thread_id, "user", request.message)
    try:
        with runtime._agent_lock:
            result = runtime.get_agent().invoke(request.message, request.user_id, request.thread_id, request.project_id)
        runtime.record_session(request.user_id, request.thread_id, request.message)
    except Exception as error:
        logger.exception("对话失败: user=%s thread=%s | 内容: %s", request.user_id, request.thread_id, message_preview)
        raise HTTPException(status_code=500, detail=f"Agent 暂时无法响应：{type(error).__name__}") from error
    messages = result.get("messages", [])
    reply = str(getattr(messages[-1], "content", "")) if messages else ""
    runtime._append_message(request.user_id, request.thread_id, "assistant", reply)
    elapsed = (time.monotonic() - started) * 1000
    logger.info("对话完成: user=%s thread=%s | 耗时=%.0fms | 回复前%d字", request.user_id, request.thread_id, elapsed, len(reply))
    for step in result.get("trace", []):
        logger.info("  [trace] %s", step)
    logger.info("  [关键帧] %d 条: %s", len(result.get("key_frames", [])), " | ".join(result.get("key_frames", [])))
    return {
        "reply": reply,
        "trace": result.get("trace", []),
        "key_frames": result.get("key_frames", []),
    }


@app.get("/api/sessions")
def sessions(user_id: str = "学员") -> dict[str, Any]:
    return {"results": runtime.list_sessions(user_id)}


@app.post("/api/sessions")
def create_session(request: SessionRequest) -> dict[str, str]:
    runtime.record_session(request.user_id, request.thread_id, "新对话")
    return {"thread_id": request.thread_id, "title": "新对话"}


@app.get("/api/sessions/{thread_id}")
def session(thread_id: str, user_id: str = "学员") -> dict[str, Any]:
    try:
        return {"messages": runtime.session_messages(user_id, thread_id)}
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"会话暂时无法读取：{type(error).__name__}") from error


@app.delete("/api/sessions/{thread_id}")
def delete_session(thread_id: str, user_id: str = "学员") -> dict[str, str]:
    try:
        runtime.delete_session(user_id, thread_id)
        return {"status": "deleted"}
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"会话暂时无法删除：{type(error).__name__}") from error


@app.get("/api/memories")
def memories(user_id: str = "学员", thread_id: str = "课堂演示", project_id: str | None = None) -> dict[str, Any]:
    try:
        with runtime._agent_lock:
            result = runtime.get_agent().memory.get_all(filters={"user_id": user_id, "thread_id": thread_id, "project_id": project_id})
        return {"results": result.get("results", result) if isinstance(result, dict) else result}
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"记忆暂时无法读取：{type(error).__name__}") from error


@app.delete("/api/memories/{memory_id}")
def forget(memory_id: str, user_id: str = "学员") -> dict[str, str]:
    try:
        with runtime._agent_lock:
            memory = runtime.get_agent().memory
            visible = memory.get_all(filters={"user_id": user_id})
            items = visible.get("results", visible) if isinstance(visible, dict) else visible
            if not any(str(item.get("id")) == memory_id for item in items):
                raise HTTPException(status_code=404, detail="未找到属于当前用户的记忆")
            memory.delete(memory_id, user_id=user_id)
        return {"status": "deleted"}
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"记忆暂时无法删除：{type(error).__name__}") from error


if __name__ == "__main__":
    import logging.config
    import uvicorn

    level = os.getenv("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(level=getattr(logging, level, logging.INFO), format="%(asctime)s %(levelname)-7s %(name)s | %(message)s")
    logger.info("日志级别=%s（设置 LOG_LEVEL=DEBUG 可打印完整注入提示词）", level)
    uvicorn.run(app, host=os.getenv("WEB_HOST", "127.0.0.1"), port=int(os.getenv("WEB_PORT", "8000")), reload=False)
