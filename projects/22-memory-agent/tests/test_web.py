import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient

from memory_agent import web


class FakeWebMemory:
    def get_all(self, *, filters):
        return {"results": [{"id": "m1", "memory": "主要使用 Python", "tier": "core", "status": "active"}]}

    def delete(self, memory_id, user_id=None):
        assert memory_id == "m1"
        assert user_id == "学员"


class FakeWebAgent:
    memory = FakeWebMemory()
    agent = SimpleNamespace(
        get_state=lambda config: SimpleNamespace(
            values={
                "user_id": "学员",
                "messages": [SimpleNamespace(type="human", content="你好"), SimpleNamespace(type="ai", content="收到：你好")],
            }
        )
    )

    def invoke(self, message, user_id, thread_id, project_id=None):
        return {"messages": [SimpleNamespace(content=f"收到：{message}")], "trace": ["[召回] 命中=1"]}


def test_web_health_and_index():
    client = TestClient(web.app)
    assert client.get("/api/health").json() == {"status": "ok", "version": "sessions-2"}
    response = client.get("/")
    assert response.status_code == 200
    assert "Memory Agent Lab" in response.text


def _web_db_with_messages() -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:", check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute(
        "CREATE TABLE web_sessions (user_id TEXT, thread_id TEXT, title TEXT, updated_at TEXT, PRIMARY KEY (user_id, thread_id))"
    )
    connection.execute(
        """CREATE TABLE web_messages (
            user_id TEXT NOT NULL, thread_id TEXT NOT NULL, seq INTEGER NOT NULL,
            role TEXT NOT NULL, content TEXT NOT NULL, PRIMARY KEY (user_id, thread_id, seq)
        )"""
    )
    return connection


def test_session_history_uses_persisted_messages_not_compressed_checkpoint_state():
    # 关键回归：前端历史来自 web_messages 持久化表，而不是 checkpoint 里被
    # SummarizationMiddleware 压缩成 [摘要, 最近6条] 的 state。压缩不该替换用户看到的历史。
    sessions = _web_db_with_messages()
    for seq, role, content in [
        (1, "user", "先聊 LangGraph"),
        (2, "assistant", "收到：LangGraph"),
        (3, "user", "再讲个笑话"),
        (4, "assistant", "哈哈哈哈哈"),
    ]:
        sessions.execute(
            "INSERT INTO web_messages (user_id, thread_id, seq, role, content) VALUES (?,?,?,?,?)",
            ("学员", "课堂演示", seq, role, content),
        )
    sessions.commit()
    # agent 状态已被压缩成一条摘要 + 最近两条，但这不影响前端历史。
    web.runtime.agent = SimpleNamespace(
        memory=FakeWebMemory(),
        agent=SimpleNamespace(
            get_state=lambda config: SimpleNamespace(
                values={
                    "user_id": "学员",
                    "messages": [
                        SimpleNamespace(type="human", content="Here is a summary of the conversation to date: 用户问了 LangGraph…"),
                        SimpleNamespace(type="ai", content="收到：再讲个笑话"),
                    ],
                }
            )
        ),
    )
    web.runtime.sessions = sessions
    client = TestClient(web.app)
    messages = client.get("/api/sessions/课堂演示?user_id=学员").json()["messages"]
    # 完整原始历史照常返回，且不包含冒充用户消息的「摘要」。
    assert messages == [
        {"role": "user", "content": "先聊 LangGraph"},
        {"role": "assistant", "content": "收到：LangGraph"},
        {"role": "user", "content": "再讲个笑话"},
        {"role": "assistant", "content": "哈哈哈哈哈"},
    ]


def test_web_chat_memory_session_and_delete(monkeypatch):
    sessions = _web_db_with_messages()
    monkeypatch.setattr(web.runtime, "sessions", sessions)
    deleted_threads = []
    monkeypatch.setattr(web.runtime, "checkpointer", SimpleNamespace(delete_thread=deleted_threads.append))
    web.runtime.agent = FakeWebAgent()
    client = TestClient(web.app)
    response = client.post("/api/chat", json={"message": "你好"})
    assert response.json()["reply"] == "收到：你好"
    assert response.json()["trace"] == ["[召回] 命中=1"]
    assert client.get("/api/sessions?user_id=学员").json()["results"][0]["title"] == "你好"
    assert client.get("/api/sessions/课堂演示?user_id=学员").json()["messages"] == [
        {"role": "user", "content": "你好"},
        {"role": "assistant", "content": "收到：你好"},
    ]
    created = client.post("/api/sessions", json={"user_id": "学员", "thread_id": "new-thread"})
    assert created.json() == {"thread_id": "new-thread", "title": "新对话"}
    session_list = client.get("/api/sessions?user_id=学员").json()["results"]
    assert {item["thread_id"] for item in session_list} == {"课堂演示", "new-thread"}
    assert client.get("/api/sessions/new-thread?user_id=学员").json()["messages"] == []
    assert client.delete("/api/sessions/new-thread?user_id=学员").json() == {"status": "deleted"}
    assert deleted_threads == ["new-thread"]
    assert {item["thread_id"] for item in client.get("/api/sessions?user_id=学员").json()["results"]} == {"课堂演示"}
    assert client.get("/api/memories?user_id=学员").json()["results"][0]["memory"] == "主要使用 Python"
    assert client.delete("/api/memories/m1?user_id=学员").json() == {"status": "deleted"}
