"""调用流程可视化：把「黑盒」变「玻璃盒」（控制台 + 日志文件双通道）

运行 main.py / web_app.py 时，Agent 的每一步调用都会**实时**打印到控制台，
同时**镜像落盘**到 data/logs/flow.log —— 不再需要靠猜来判断内部发生了什么。

覆盖的调用轨迹：
    [模型调用 #n]          LangChain 回调 on_llm_start  → on_llm_end（耗时 / Token 用量）
    [工具调用] tool(args)   LangChain 回调 on_tool_start → on_tool_end（入参 / 结果预览 / 耗时）
    [工具异常] / [模型异常]  错误与重试路径
    [流程] 路由/挂载/卸载/落盘  main.py / web_app.py 自身的进度点位（接入本日志后可见）

开关（环境变量）：
    FLOW_LOG_LEVEL=INFO     默认：摘要（工具名、入参、结果预览、耗时、Token）
    FLOW_LOG_LEVEL=DEBUG    额外打印每次 LLM 请求/响应全文（Token 消耗大，按需开启）
    FLOW_LOG_FILE=<路径>    自定义日志文件路径，默认 data/logs/flow.log
    MCP_LOG_LEVEL=INFO      MCP 服务子进程的日志级别（CallToolRequest / ListToolsRequest）

用法：
    logger = configure_flow_logger()          # 幂等：重复调用不会重复建 handler
    callback = build_flow_callback()          # 每次任务新建一个，避免并发串扰
    await agent.ainvoke({...}, config={"callbacks": [callback]})
"""
import logging
import logging.handlers
import os
import re
import sys
import time
from pathlib import Path

from langchain_core.callbacks import BaseCallbackHandler

BASE = Path(__file__).parent
DEFAULT_LOG_FILE = BASE / "data" / "logs" / "flow.log"

_LOGGER_NAME = "flow"
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


# 控制台颜色（Windows 控制台在 Python 下需先启用 ANSI 支持）
class _C:
    CYAN = "\033[36m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    RED = "\033[31m"
    RESET = "\033[0m"


def _enable_win_ansi() -> None:
    if os.name == "nt":
        os.system("")  # 让 cmd/PowerShell 控制台开启 ANSI 颜色


def _truncate(text, limit: int = 300) -> str:
    text = "" if text is None else str(text)
    text = text.replace("\n", " ⏎ ")
    if len(text) <= limit:
        return text
    return f"{text[:limit]}…（共{len(text)}字）"


class _PlainFormatter(logging.Formatter):
    """文件 handler 用：剥掉消息里的 ANSI 颜色码。"""

    def format(self, record):
        return _ANSI_RE.sub("", super().format(record))


# ---------------------------------------------------------------------------
# ① 配置双通道 logger（幂等）
# ---------------------------------------------------------------------------
def configure_flow_logger() -> logging.Logger:
    """配置并返回全局 flow logger：控制台（stderr）+ 文件（data/logs/flow.log）。

    重复调用不会重复添加 handler，可被 main.py 与 web_app.py 安全复用。
    """
    logger = logging.getLogger(_LOGGER_NAME)
    if logger.handlers:  # 已配置过（如 web_app 生命周期里只建一次）
        return logger

    level_name = os.getenv("FLOW_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    _enable_win_ansi()
    log_file = Path(os.getenv("FLOW_LOG_FILE", str(DEFAULT_LOG_FILE)))
    log_file.parent.mkdir(parents=True, exist_ok=True)

    logger.setLevel(logging.DEBUG)  # logger 全收，由各 handler 的 level 过滤

    # —— 控制台：带时间戳 + 颜色 ——
    console = logging.StreamHandler()
    console.setLevel(level)
    console.setFormatter(logging.Formatter(
        "%(asctime)s %(message)s", datefmt="%H:%M:%S"
    ))

    # —— 文件：完整时间戳 + 去掉颜色码，滚动 1MB × 5 ——
    fileh = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=1_000_000, backupCount=5, encoding="utf-8"
    )
    fileh.setLevel(level)
    fileh.setFormatter(_PlainFormatter(
        "%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    ))

    logger.addHandler(console)
    logger.addHandler(fileh)
    return logger


# ---------------------------------------------------------------------------
# ② LangChain 回调：模型调用 / 工具调用轨迹
# ---------------------------------------------------------------------------
class FlowCallback(BaseCallbackHandler):
    """把 Agent 的模型调用与工具调用轨迹写入 flow 日志（实时 + 落盘）。"""

    def __init__(self, logger: logging.Logger | None = None, detailed: bool | None = None):
        super().__init__()
        self.logger = logger or configure_flow_logger()
        self.detailed = detailed if detailed is not None else (
            os.getenv("FLOW_LOG_LEVEL", "INFO").upper() == "DEBUG"
        )
        self._llm = {}    # run_id -> 开始时间
        self._tools = {}  # run_id -> 开始时间
        self._count = 0

    # ---------------- 模型调用 ----------------
    def on_llm_start(self, serialized, prompts, *, run_id, **kwargs):  # noqa: ARG002
        name = (serialized or {}).get("name") or "ChatModel"
        self._count += 1
        self._llm[run_id] = time.time()
        self.logger.info(f"{_C.CYAN}[模型调用 #{self._count}] {name}{_C.RESET}")
        if self.detailed:
            for i, p in enumerate(prompts or [], 1):
                self.logger.debug(f"    └─ 请求 {i}: {_truncate(p, 800)}")

    def on_llm_end(self, response, *, run_id, **kwargs):  # noqa: ARG002
        t0 = self._llm.pop(run_id, None) or time.time()
        usage = self._token_usage(response)
        self.logger.info(
            f"{_C.CYAN}    └─ 完成 {time.time() - t0:.1f}s"
            f"{('  tokens 入/出 ' + usage) if usage else ''}{_C.RESET}"
        )
        if self.detailed:
            self.logger.debug(f"    └─ 响应: {_truncate(self._response_text(response), 800)}")

    def on_llm_error(self, error, *, run_id, **kwargs):  # noqa: ARG002
        self._llm.pop(run_id, None)
        self.logger.error(f"{_C.RED}[模型异常] {error}{_C.RESET}")

    # ---------------- 工具调用 ----------------
    def on_tool_start(self, serialized, input_str, *, run_id, **kwargs):  # noqa: ARG002
        name = (serialized or {}).get("name") or "tool"
        self._tools[run_id] = time.time()
        self.logger.info(f"{_C.GREEN}[工具调用] {name}({_truncate(input_str, 160)}){_C.RESET}")

    def on_tool_end(self, output, *, run_id, **kwargs):  # noqa: ARG002
        t0 = self._tools.pop(run_id, None) or time.time()
        self.logger.info(
            f"{_C.GREEN}    └─ 返回 ({time.time() - t0:.1f}s) {_truncate(output, 300)}{_C.RESET}"
        )

    def on_tool_error(self, error, *, run_id, **kwargs):  # noqa: ARG002
        self._tools.pop(run_id, None)
        self.logger.error(f"{_C.RED}[工具异常] {error}{_C.RESET}")

    # ---------------- 辅助 ----------------
    @staticmethod
    def _token_usage(response) -> str:
        try:
            llm_output = getattr(response, "llm_output", None) or {}
            usage = llm_output.get("token_usage") or llm_output.get("usage") or {}
            p = usage.get("prompt_tokens") or usage.get("input_tokens")
            c = usage.get("completion_tokens") or usage.get("output_tokens")
            if p is None and c is None:
                return ""
            return f"{p}/{c}"
        except Exception:  # noqa: BLE001 —— 各家实现字段不一，拿不到就不展示
            return ""

    @staticmethod
    def _response_text(response) -> str:
        try:
            gens = getattr(response, "generations", None)
            if gens and gens[0]:
                msg = gens[0][0]
                if isinstance(msg, dict):
                    return str(msg.get("text", ""))
                return str(getattr(msg, "text", ""))
        except Exception:  # noqa: BLE001
            pass
        return ""


# ---------------------------------------------------------------------------
# ③ 便捷工厂
# ---------------------------------------------------------------------------
def build_flow_callback(logger: logging.Logger | None = None) -> FlowCallback:
    """每次审核任务新建一个 callback（并发任务各自独立，run_id 字典互不串扰）。"""
    return FlowCallback(logger)
