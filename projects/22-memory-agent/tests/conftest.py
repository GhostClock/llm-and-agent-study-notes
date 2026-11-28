import sys
import re
import uuid
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.chat_models import SimpleChatModel
from langchain_core.messages import AIMessage, BaseMessage

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from memory_agent.memory import ProductionMemory


class TestChatModel(SimpleChatModel):
    @property
    def _llm_type(self) -> str:
        return "test-chat-model"

    def _call(self, messages: list[BaseMessage], **kwargs: Any) -> str:
        user_text = str(getattr(messages[-1], "content", ""))
        memory = next(
            (str(getattr(message, "content", "")) for message in messages if str(getattr(message, "content", "")).startswith("<user_memory>")),
            "",
        )
        if "刚才说了什么偏好" in user_text:
            remembered = memory.replace("<user_memory>", "").replace("</user_memory>", "").strip()
            return f"我记得：{remembered or '还没有长期偏好。'}"
        return f"收到：{user_text}"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "TestChatModel":
        return self


class JudgeModel:
    """假的冲突判定模型：语言从 Python 变成 Go 时判定为 supersede，其余判定 keep。"""

    def invoke(self, messages, **kwargs):
        text = " ".join(str(getattr(m, "content", "")) for m in messages)
        if "主要使用 Go" in text and "主要使用 Python" in text:
            return AIMessage(content="supersede")
        return AIMessage(content="keep")


class FakeMem0:
    def __init__(self):
        self.items = {}
        self.histories = {}
        self.add_calls = 0

    def add(self, messages, *, user_id=None, metadata=None, **kwargs):
        self.add_calls += 1
        text = " ".join(message.get("content", "") for message in messages if message.get("role") == "user")
        candidates = []
        for language in ("Python", "Go", "JavaScript", "TypeScript", "Java", "Rust"):
            if language.lower() in text.lower():
                candidates.append(("preferred_language", f"主要使用 {language}"))
        for style in ("简短", "详细"):
            if style in text:
                candidates.append(("response_style", f"回复偏好：{style}"))
        bucket = self.items.setdefault(user_id, [])
        results = []
        for key, memory in candidates:
            existing = next((item for item in bucket if item["key"] == key), None)
            now = "2026-08-25T00:00:00+00:00"
            if existing and existing["memory"] != memory:
                existing.update(memory=memory, metadata={**existing["metadata"], **(metadata or {})}, updated_at=now)
                event = "UPDATE"
                item = existing
            elif existing:
                event = "NOOP"
                item = existing
            else:
                item = {
                    "id": str(uuid.uuid4()),
                    "key": key,
                    "memory": memory,
                    "metadata": dict(metadata or {}),
                    "created_at": now,
                    "updated_at": now,
                }
                bucket.append(item)
                event = "ADD"
            result = {"id": item["id"], "memory": item["memory"], "event": event}
            results.append(result)
            self.histories.setdefault(item["id"], []).append(result)
        return {"results": results}

    def search(self, query, *, top_k=20, filters=None, **kwargs):
        user_id = (filters or {})["user_id"]
        query_terms = set(re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]", query.lower()))
        results = []
        for item in self.items.get(user_id, []):
            memory_terms = set(re.findall(r"[A-Za-z0-9]+|[\u4e00-\u9fff]", item["memory"].lower()))
            score = len(query_terms & memory_terms) / max(1, len(query_terms))
            if any(word in query for word in ("偏好", "之前", "记得")):
                score = max(score, 0.7)
            results.append({**item, "score": score})
        results.sort(key=lambda item: item["score"], reverse=True)
        return {"results": results[:top_k]}

    def get_all(self, *, filters=None, top_k=20, **kwargs):
        return {"results": [dict(item) for item in self.items.get((filters or {})["user_id"], [])][:top_k]}

    def delete(self, memory_id):
        for bucket in self.items.values():
            bucket[:] = [item for item in bucket if item["id"] != memory_id]

    def delete_all(self, user_id=None, **kwargs):
        self.items[user_id] = []

    def history(self, memory_id):
        return list(self.histories.get(memory_id, []))


@pytest.fixture
def test_model():
    return TestChatModel()


@pytest.fixture
def memory_factory(tmp_path):
    counter = 0

    def create():
        nonlocal counter
        counter += 1
        return ProductionMemory(FakeMem0(), tmp_path / f"governance-{counter}.sqlite")

    return create
