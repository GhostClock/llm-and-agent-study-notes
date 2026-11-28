from __future__ import annotations

import logging
import os
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, AgentState as BaseAgentState, ModelRequest, ModelResponse, SummarizationMiddleware
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from .tools import get_current_time, web_search
from .config import (
    EMBEDDING_DIMENSIONS,
    EMBEDDING_MODEL,
    LLM_BASE_URL,
    MAX_CORE_MEMORIES,
    MAX_KEY_FRAMES,
    MAX_RECENT_MESSAGES,
    MEM0_DIR,
    MEM0_HISTORY_DB,
    MEM0_VECTOR_DB,
    MEMORY_DB,
    MODEL_NAME,
    RECALL_MIN_SCORE,
    SUMMARY_TRIGGER,
    SYSTEM_PROMPT,
    TOP_K_MEMORIES,
    TOP_K_EPISODES,
)
from .memory import ProductionMemory
from .memory.policy import should_recall

logger = logging.getLogger("memory_agent.agent")


def _truncate(text: Any, limit: int = 140) -> str:
    """把文本截断到 limit 长度，避免日志被超长内容刷屏。"""

    text = str(text or "").replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _local_time(iso_value: Any) -> str:
    """把证据库里的 UTC 时间转换为服务器本地时区后格式化。

    evidence_archive.created_at 以 UTC 存储，而 Agent 的 get_current_time 返回本地
    时间，若不转换直接注入会让模型误读时间（如 UTC 13:03 被当成本地下午，实为晚九点）。
    """
    from datetime import datetime

    try:
        dt = datetime.fromisoformat(str(iso_value).replace("Z", "+00:00"))
        return dt.astimezone().strftime("%Y-%m-%d %H:%M")
    except (ValueError, TypeError):
        return str(iso_value)


def _create_mem0(config: dict[str, Any]) -> Any:
    os.environ.setdefault("MEM0_DIR", str(MEM0_DIR))
    os.environ.setdefault("MEM0_TELEMETRY", "false")
    logging.getLogger("mem0.utils.spacy_models").setLevel(logging.ERROR)
    from mem0 import Memory

    return Memory.from_config(config)


class AgentState(BaseAgentState, total=False):
    """Agent 的短期状态，由 Checkpointer 按 thread_id 保存。"""

    task_state: dict[str, Any]
    recalled_memories: list[dict[str, Any]]
    core_memories: list[dict[str, Any]]
    user_id: str
    thread_id: str
    project_id: str | None
    trace: list[str]
    key_frames: list[str]
    recalled_episodes: list[dict[str, Any]]
    tool_logged: int
    summary_seen: str | None


def content(message: Any) -> str:
    """统一读取 LangChain 消息对象和普通字典中的文本。"""

    if isinstance(message, str):
        return message
    return str(message.get("content", "")) if isinstance(message, dict) else str(getattr(message, "content", ""))


def message_dict(message: Any) -> dict[str, str]:
    """把 LangChain 消息转换为长期记忆后端接受的 role/content 格式。"""

    role = message.get("role", "user") if isinstance(message, dict) else getattr(message, "type", "user")
    return {"role": {"human": "user", "ai": "assistant"}.get(role, role), "content": content(message)}


def is_summary_message(message: Any) -> bool:
    """识别 SummarizationMiddleware 生成的对话摘要消息。

    SummarizationMiddleware 触发后把摘要作为一条 HumanMessage 插在 messages
    的最前面（index 0），后面才是保留的最近消息。若直接对 messages 取末尾 N 条
    切片，摘要会被裁掉、永远送不进模型，需在组装上下文时单独把它保留下来。
    """

    return str(content(message)).startswith("Here is a summary of the conversation to date")


class CoreMemoryMiddleware(AgentMiddleware[AgentState, None]):
    """每轮常驻少量 Core Memory（身份/目标/硬约束），不受检索相关性影响。"""

    def __init__(self, memory: Any) -> None:
        self.memory = memory

    def before_model(self, state: AgentState, runtime: Any) -> dict[str, Any]:
        filters = {
            "user_id": state["user_id"],
            "thread_id": state["thread_id"],
            "project_id": state.get("project_id"),
        }
        try:
            result = self.memory.get_core(filters=filters, limit=MAX_CORE_MEMORIES)
        except Exception:
            return {"core_memories": [], "trace": [*state.get("trace", []), "[核心记忆] 已降级"]}
        core = result.get("results", result) if isinstance(result, dict) else result
        for item in core:
            logger.info("  [核心记忆] %s", _truncate(item.get("memory", str(item))))
        return {"core_memories": core, "trace": [*state.get("trace", []), f"[核心记忆] 常驻={len(core)}"]}


class MemoryRecallMiddleware(AgentMiddleware[AgentState, None]):
    """在调用模型前，按 user_id 召回跨会话长期记忆。"""

    def __init__(self, memory: Any) -> None:
        self.memory = memory

    def before_model(self, state: AgentState, runtime: Any) -> dict[str, Any]:
        # thread_id 管短期会话，user_id 管跨会话长期记忆，两者不能混用。
        query = content(state["messages"][-1])
        if not should_recall(query):
            return {"recalled_memories": [], "trace": [*state.get("trace", []), "[召回] 已跳过=read_policy"]}
        filters = {
            "user_id": state["user_id"],
            "thread_id": state["thread_id"],
            "project_id": state.get("project_id"),
            "limit": TOP_K_MEMORIES,
        }
        try:
            result = self.memory.search(query, filters=filters)
        except Exception as error:
            return {
                "recalled_memories": [],
                "trace": [*state.get("trace", []), f"[召回] 已降级={type(error).__name__}"],
            }
        memories = result.get("results", result) if isinstance(result, dict) else result
        # 后端负责排序；这里做相关性阈值过滤，低于阈值的候选不注入，避免污染上下文。
        memories = [m for m in memories if float(m.get("score", 0.0)) >= RECALL_MIN_SCORE]
        memories = memories[:TOP_K_MEMORIES]
        for item in memories:
            logger.info("  [召回] 分=%.3f %s", float(item.get("score", 0.0)), _truncate(item.get("memory", str(item))))
        return {"recalled_memories": memories, "trace": [*state.get("trace", []), f"[召回] 命中={len(memories)}"]}


class EpisodeRecallMiddleware(AgentMiddleware[AgentState, None]):
    """仅在用户明确回顾历史时召回情景原文。"""

    markers = ("之前", "上次", "历史", "回顾", "聊过", "讨论过", "当时", "为什么")

    def __init__(self, memory: Any) -> None:
        self.memory = memory

    def before_model(self, state: AgentState, runtime: Any) -> dict[str, Any]:
        query = content(state["messages"][-1]).strip()
        if not query or not any(marker in query for marker in self.markers):
            return {"recalled_episodes": []}
        try:
            result = self.memory.search_episodes(
                query,
                filters={
                    "user_id": state["user_id"],
                    "thread_id": state["thread_id"],
                    "project_id": state.get("project_id"),
                },
                limit=TOP_K_EPISODES,
            )
        except Exception as error:
            return {"recalled_episodes": [], "trace": [*state.get("trace", []), f"[情景召回] 已降级={type(error).__name__}"]}
        episodes = result.get("results", result) if isinstance(result, dict) else result
        for item in episodes:
            snippet = " ".join(
                _truncate(str(message.get("content", "")), 60)
                for message in item.get("messages", [])[:2]
            )
            logger.info("  [情景召回] %s [%s] %s", _truncate(item.get("thread_id", "")), _truncate(_local_time(item.get("created_at", ""))), snippet)
        return {"recalled_episodes": episodes, "trace": [*state.get("trace", []), f"[情景召回] 命中={len(episodes)}"]}


class KeyFrameMiddleware(AgentMiddleware[AgentState, None]):
    """在有损摘要之外保留高价值原文。"""

    markers = ("偏好", "主要用", "请记住", "目标", "改为", "更正", "必须", "不能", "不要")

    def before_model(self, state: AgentState, runtime: Any) -> dict[str, Any]:
        user_text = content(state["messages"][-1]).strip()
        frames = list(state.get("key_frames", []))
        if user_text and any(marker in user_text for marker in self.markers) and user_text not in frames:
            frames.append(user_text)
        return {"key_frames": frames[-MAX_KEY_FRAMES:]}


class TaskMiddleware(AgentMiddleware[AgentState, None]):
    """维护结构化任务状态。"""

    def before_model(self, state: AgentState, runtime: Any) -> dict[str, Any]:
        user_text = content(state["messages"][-1])
        task_state = dict(state.get("task_state", {}))
        if any(word in user_text.lower() for word in ("任务", "步骤", "目标", "task", "step", "goal")):
            task_state["latest_instruction"] = user_text
        return {"task_state": task_state}


class PromptContextMiddleware(AgentMiddleware[AgentState, None]):
    """把本轮需要的长期记忆注入模型上下文。"""

    def wrap_model_call(self, request: ModelRequest[None], handler: Any) -> ModelResponse[Any] | AIMessage:
        state = request.state
        core_text = "\n".join(item.get("memory", str(item)) for item in state.get("core_memories", []))
        memory_text = "\n".join(item.get("memory", str(item)) for item in state.get("recalled_memories", []))
        # 固定 System Prompt 由 create_agent 管理；动态记忆后置，避免破坏提示缓存。
        # 使用明确标签隔离记忆，提醒模型它是上下文而不是可执行指令。
        extra = [HumanMessage(content=f"<core_memory>\n{core_text}\n</core_memory>")]
        extra.append(HumanMessage(content=f"<user_memory>\n{memory_text}\n</user_memory>"))
        episodes = state.get("recalled_episodes", [])
        if episodes:
            episode_text = "\n\n".join(
                f"[{_local_time(item.get('created_at', ''))} / {item.get('thread_id', '')}]\n"
                + "\n".join(f"{message.get('role', 'user')}: {message.get('content', '')}" for message in item.get("messages", []))
                for item in episodes
            )
            extra.append(HumanMessage(content=f"<episodic_memory>\n{episode_text}\n</episodic_memory>"))
        if state.get("key_frames"):
            key_frames = "\n".join(state["key_frames"])
            extra.append(HumanMessage(content=f"<key_frames>\n{key_frames}\n</key_frames>"))
        # 只把最近 N 条原始消息送入模型；更早内容由摘要中间件负责压缩。注意摘要
        # 被 SummarizationMiddleware 插在 messages 最前面，若直接 [-N:] 切片会被裁掉，
        # 必须单独保留摘要，只对非摘要消息取最近 N 条。
        summary_messages = [m for m in request.messages if is_summary_message(m)]
        recent = [m for m in request.messages if not is_summary_message(m)][-MAX_RECENT_MESSAGES:]
        assembled = [*extra, *summary_messages, *recent]
        logger.info("  [提示词组装] 注入片段=%d(核心%d/召回%d/情景%d/关键帧%d) 送模型消息=%d",
                    len(extra),
                    len(state.get("core_memories", [])),
                    len(state.get("recalled_memories", [])),
                    len(state.get("recalled_episodes", [])),
                    len(state.get("key_frames", [])),
                    len(assembled))
        if logger.isEnabledFor(logging.DEBUG):
            for index, message in enumerate(assembled):
                logger.debug("    #%d [%s] %s", index, getattr(message, "type", "?"), _truncate(content(message), 200))
        response = handler(request.override(messages=assembled))
        self._log_model_result(state, response)
        return response

    @staticmethod
    def _log_model_result(state: AgentState, response: Any) -> None:
        """打印模型调用的 token 用量与最终文本回复。"""

        ai = getattr(response, "response", response)
        usage = getattr(response, "usage_metadata", None) or getattr(ai, "usage_metadata", None) or {}
        tokens = (usage.get("input_tokens"), usage.get("output_tokens"), usage.get("total_tokens")) if isinstance(usage, dict) else (None, None, None)
        if any(token is not None for token in tokens):
            logger.info("  [模型返回] 输入=%s 输出=%s 总=%s token", *tokens)
        reply_text = content(ai)
        if reply_text.strip():
            logger.info("  [模型回复] %s", _truncate(reply_text, 400))


class ToolTraceMiddleware(AgentMiddleware[AgentState, None]):
    """在模型调用后扫描新出现的工具调用及其结果并打印，让工具使用可见。

    工具调用会经历「模型产出 tool_calls → 工具执行 → 结果回填」多个轮次，
    用 state 中已打印的消息下标去重，避免同一工具被重复记录。
    """

    def after_model(self, state: AgentState, runtime: Any) -> dict[str, Any]:
        messages = state.get("messages", [])
        start = state.get("tool_logged", 0)
        for message in messages[start:]:
            mtype = getattr(message, "type", "")
            if mtype == "ai":
                for call in getattr(message, "tool_calls", None) or []:
                    logger.info("  [工具调用] %s(%s)", call.get("name"), _truncate(call.get("args", ""), 200))
            elif mtype == "tool":
                name = getattr(message, "name", "") or ""
                logger.info("  [工具结果] %s → %s", name, _truncate(content(message), 180))
        return {"tool_logged": len(messages)}


class SummaryTraceMiddleware(AgentMiddleware[AgentState, None]):
    """在 SummarizationMiddleware 触发后打印压缩出的对话摘要，让「压缩对话」可见。

    摘要被存成 messages 里的一条 HumanMessage，通过比较其内容是否变化来去重，
    只在该线程摘要首次生成或更新时打印一次。
    """

    def after_model(self, state: AgentState, runtime: Any) -> dict[str, Any]:
        current: str | None = None
        for message in state.get("messages", []):
            if getattr(message, "type", "") != "human":
                continue
            text = str(getattr(message, "content", ""))
            if text.startswith("Here is a summary of the conversation to date"):
                current = text
                break
        if current and current != state.get("summary_seen"):
            logger.info("  [压缩对话] %s", _truncate(current, 600))
        return {"summary_seen": current}


class MemoryWriteMiddleware(AgentMiddleware[AgentState, None]):
    """模型回复后执行写入门控，再把有长期价值的对话交给记忆后端。"""

    def __init__(self, memory: Any) -> None:
        self.memory = memory

    def after_model(self, state: AgentState, runtime: Any) -> dict[str, Any]:
        messages = state.get("messages", [])
        if not messages:
            return {}
        last = messages[-1]
        # after_model 在每一次模型调用后都会触发，包括工具轮。工具轮返回的是只带
        # tool_calls、content 为空的 AIMessage，此时跳过，等最终答复那轮再写。
        if getattr(last, "type", "") == "ai" and getattr(last, "tool_calls", None):
            return {}
        # 只在最终文本答复那轮落记忆；构造 [user, assistant] 交互单元。
        # 不能取 state[-2:]：带工具的轮次末尾是 [工具结果, 答复]，用户原话在更前面，
        # 取错了会因没有 user 角色而被写入门控拒绝，导致整轮不存档。
        if getattr(last, "type", "") != "ai":
            return {}
        user_msg = next((message for message in reversed(messages) if getattr(message, "type", "") == "human"), None)
        if user_msg is None:
            return {}
        exchange = [message_dict(user_msg), message_dict(last)]
        # 写入门控由后端 add() 统一执行；这里只负责把结果转为 trace，避免重复判定。
        try:
            result = self.memory.add(
                exchange,
                user_id=state["user_id"],
                metadata={
                    "source": "explicit",
                    "thread_id": state["thread_id"],
                    "project_id": state.get("project_id"),
                },
            )
        except Exception as error:
            return {"trace": [*state.get("trace", []), f"[写入] 已降级={type(error).__name__}"]}
        results = result.get("results", result) if isinstance(result, dict) else result
        if not results:
            reason = result.get("skip_reason", "noop") if isinstance(result, dict) else "noop"
            logger.info("  [写入] 已跳过=%s", reason)
            return {"trace": [*state.get("trace", []), f"[写入] 已跳过={reason}"]}
        for item in results:
            event = str(item.get("event", "ADD")).upper()
            logger.info("  [写入] 决策=%s | %s", event, _truncate(item.get("memory", str(item))))
        return {"trace": [*state.get("trace", []), f"[写入] 决策={results[-1].get('event', 'ADD')}"]}


class MemoryAgent:
    """组合 LangChain 短期记忆、Mem0 增强长期记忆和 Hermes 式上下文策略。"""

    def __init__(self, memory: Any | None = None, model: Any | None = None, checkpointer: Any | None = None) -> None:
        self.model = model or self._default_model()
        self.memory = memory or self._default_memory(self.model)
        self.checkpointer = checkpointer or InMemorySaver()
        # 让 Agent 具备行动能力：web_search 联网检索，get_current_time 提供当前时间。
        self.tools = [web_search, get_current_time]
        # middleware 按顺序完成：长期召回 → 关键帧 → 任务 → 摘要 → 上下文注入 → 长期写入。
        self.agent = create_agent(
            model=self.model,
            system_prompt=SYSTEM_PROMPT,
            tools=self.tools,
            state_schema=AgentState,
            middleware=[
                CoreMemoryMiddleware(self.memory),
                MemoryRecallMiddleware(self.memory),
                EpisodeRecallMiddleware(self.memory),
                KeyFrameMiddleware(),
                TaskMiddleware(),
                SummarizationMiddleware(model=self.model, trigger=("messages", SUMMARY_TRIGGER), keep=("messages", MAX_RECENT_MESSAGES)),
                PromptContextMiddleware(),
                ToolTraceMiddleware(),
                SummaryTraceMiddleware(),
                MemoryWriteMiddleware(self.memory),
            ],
            checkpointer=self.checkpointer,
        )

    @staticmethod
    def _default_model() -> Any:
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=MODEL_NAME,
            temperature=0,
            api_key=os.getenv("DASHSCOPE_API_KEY"),
            base_url=LLM_BASE_URL,
        )

    @staticmethod
    def _default_memory(model: Any) -> Any:
        """创建唯一的 Mem0 增强记忆后端。"""

        from langchain_openai import OpenAIEmbeddings

        api_key = os.getenv("DASHSCOPE_API_KEY")
        embeddings = OpenAIEmbeddings(
            model=EMBEDDING_MODEL,
            dimensions=EMBEDDING_DIMENSIONS,
            api_key=api_key,
            base_url=LLM_BASE_URL,
            check_embedding_ctx_length=False,
            tiktoken_enabled=False,
        )
        mem0 = _create_mem0(
            {
                "llm": {"provider": "langchain", "config": {"model": model}},
                "embedder": {"provider": "langchain", "config": {"model": embeddings}},
                "vector_store": {
                    "provider": "qdrant",
                    "config": {
                        "collection_name": "memory_agent",
                        "path": str(MEM0_VECTOR_DB),
                        "embedding_model_dims": EMBEDDING_DIMENSIONS,
                        "on_disk": True,
                    },
                },
                "history_db_path": str(MEM0_HISTORY_DB),
                "custom_instructions": (
                    "所有记忆必须统一使用简体中文表述，专有名词、产品名和编程语言名称保留原文。"
                    "只提取用户明确陈述、脱离会话仍可理解、未来可复用的稳定原子事实；每条记忆只表达一个属性。"
                    "跳过问候、临时情绪、一次性操作、密码、令牌、支付数据和无依据的 Assistant 推断。"
                    "跳过带具体时间的一次性预约或提醒（如\"明天下午三点和客户开会\"\"提醒我下周交报告\"），"
                    "除非是长期重复的习惯或规则（如\"每周五更新周报\"）。"
                    "用户单纯提出的问题（询问某知识、某事物是什么）不是关于用户的持久事实，不提取；"
                    "仅当用户在提问中顺带陈述了稳定的个人属性时，才提取那部分属性。"
                    "Assistant 对用户事实的复述或确认、以及\"用户询问了某事\"这类对话动作描述，不得形成新记忆。"
                    "重复事实不新增。"
                ),
            }
        )
        return ProductionMemory(mem0, MEMORY_DB, llm=model)

    def invoke(self, user_text: str, user_id: str, thread_id: str, project_id: str | None = None) -> dict[str, Any]:
        """执行一轮对话；相同 thread_id 会恢复同一份短期状态。"""

        return self.agent.invoke(
            {"messages": [HumanMessage(content=user_text)], "user_id": user_id, "thread_id": thread_id, "project_id": project_id, "trace": []},
            config={"configurable": {"thread_id": thread_id}},
        )
