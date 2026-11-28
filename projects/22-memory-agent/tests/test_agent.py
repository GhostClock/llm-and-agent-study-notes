from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from memory_agent.agent import MemoryAgent


class _ToolCallModel(BaseChatModel):
    """先返回一次工具调用，再返回最终文本答复，用于验证工具轮的证据存档。"""

    _counter: int = 0

    @property
    def _llm_type(self) -> str:
        return "tool-call-model"

    def bind_tools(self, tools: object, **kwargs: object) -> "_ToolCallModel":
        return self

    def _generate(self, messages, **kwargs):
        self._counter += 1
        if self._counter == 1:
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="", tool_calls=[{"name": "get_current_time", "args": {}, "id": "c1"}]))])
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="现在时间是 12:00"))])


def test_tool_call_turn_is_archived_as_user_assistant_exchange(memory_factory):
    memory = memory_factory()
    agent = MemoryAgent(memory=memory, model=_ToolCallModel())
    agent.invoke("langgraph是什么", "alice", "thread-1")

    evidence = memory.export_user("alice")["evidence"]
    assert len(evidence) == 1
    exchange = __import__("json").loads(evidence[0]["messages_json"])
    assert [message["role"] for message in exchange] == ["user", "assistant"]
    assert exchange[0]["content"] == "langgraph是什么"
    assert exchange[1]["content"] == "现在时间是 12:00"



def test_cross_thread_recall_and_trace(memory_factory, test_model):
    memory = memory_factory()
    agent = MemoryAgent(memory=memory, model=test_model)
    first = agent.invoke("我主要用 Python，回复尽量简短", "alice", "thread-1")
    second = agent.invoke("我刚才说了什么偏好？", "alice", "thread-2")
    assert "主要使用 Python" in second["messages"][-1].content
    assert any(item.startswith("[召回]") for item in first["trace"])


def test_thread_state_isolated_but_memory_shared_by_user(memory_factory, test_model):
    memory = memory_factory()
    agent = MemoryAgent(memory=memory, model=test_model)
    agent.invoke("我主要用 Go", "alice", "thread-1")
    result = agent.invoke("我刚才说了什么偏好？", "alice", "thread-2")
    assert "主要使用 Go" in result["messages"][-1].content
    first_state = agent.agent.get_state({"configurable": {"thread_id": "thread-1"}}).values
    second_state = agent.agent.get_state({"configurable": {"thread_id": "thread-2"}}).values
    assert first_state["messages"][-1].content != second_state["messages"][-1].content


def test_summarization_preserves_recent_context(memory_factory, test_model):
    agent = MemoryAgent(memory=memory_factory(), model=test_model)
    result = {}
    for index in range(6):
        result = agent.invoke(f"任务步骤 {index}", "alice", "long-thread")
    assert result["task_state"]["latest_instruction"] == "任务步骤 5"
    assert len(result["messages"]) <= 8


class _RecordingModel(BaseChatModel):
    """记录每次送入模型的完整消息列表，用于验证摘要是否真正进入上下文。

    `_calls` 用下划线私有属性 + object.__setattr__ 绕过 pydantic 字段校验。
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        object.__setattr__(self, "_calls", [])

    @property
    def _llm_type(self) -> str:
        return "recording-chat-model"

    def bind_tools(self, tools: object, **kwargs: object) -> "_RecordingModel":
        return self

    def _generate(self, messages, **kwargs):
        self._calls.append(list(messages))
        last = str(getattr(messages[-1], "content", ""))
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=f"收到：{last}"))])


def test_summary_message_reaches_model(memory_factory):
    """摘要不能只被写进 state/打日志，必须真正出现在送给模型的上下文里。

    回归：PromptContextMiddleware 原来用 request.messages[-6:] 切片，而摘要被
    SummarizationMiddleware 插在 messages 最前面，会被裁掉。修复后应保留摘要。
    """
    model = _RecordingModel()
    agent = MemoryAgent(memory=memory_factory(), model=model)
    for index in range(7):  # 7 轮 x (user+assistant) 足够越过 10 条触发阈值
        agent.invoke(f"任务步骤 {index}", "alice", "long-thread")

    assert any(
        any(str(getattr(message, "content", "")).startswith("Here is a summary of the conversation to date")
            for message in call)
        for call in model._calls
    )


def test_write_gate_blocks_greeting_in_agent(memory_factory, test_model):
    memory = memory_factory()
    agent = MemoryAgent(memory=memory, model=test_model)
    result = agent.invoke("你好", "alice", "thread-1")
    assert memory.get_all(filters={"user_id": "alice"})["results"] == []
    assert "[写入] 已跳过=one_off_message" in result["trace"]


def test_key_frame_preserves_exact_high_value_statement(memory_factory, test_model):
    agent = MemoryAgent(memory=memory_factory(), model=test_model)
    result = agent.invoke("我的目标改为本周完成上线", "alice", "thread-1")

    assert result["key_frames"] == ["我的目标改为本周完成上线"]


def test_historical_question_recalls_episode(memory_factory, test_model):
    agent = MemoryAgent(memory=memory_factory(), model=test_model)
    agent.invoke("我们决定采用 Python", "alice", "old-thread", "course-a")

    result = agent.invoke("之前决定采用什么？", "alice", "new-thread", "course-a")

    assert any(item.startswith("[情景召回] 命中=1") for item in result["trace"])


def test_memory_recall_failure_degrades_without_crashing_agent(memory_factory, test_model, monkeypatch):
    memory = memory_factory()

    def fail_search(*args, **kwargs):
        raise RuntimeError("memory unavailable")

    monkeypatch.setattr(memory, "search", fail_search)
    agent = MemoryAgent(memory=memory, model=test_model)

    result = agent.invoke("帮我继续任务", "alice", "thread-1")

    assert result["messages"][-1].content == "收到：帮我继续任务"
    assert "[召回] 已降级=RuntimeError" in result["trace"]


def test_memory_write_failure_degrades_without_losing_response(memory_factory, test_model, monkeypatch):
    memory = memory_factory()

    def fail_add(*args, **kwargs):
        raise RuntimeError("memory unavailable")

    monkeypatch.setattr(memory, "add", fail_add)
    agent = MemoryAgent(memory=memory, model=test_model)

    result = agent.invoke("帮我继续任务", "alice", "thread-1")

    assert result["messages"][-1].content == "收到：帮我继续任务"
    assert "[写入] 已降级=RuntimeError" in result["trace"]
