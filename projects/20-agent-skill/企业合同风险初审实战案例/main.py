"""
企业合同风险初审 Skill —— 企业级完整实战闭环
================================================

技术栈：LangChain deepagents + DeepSeek（OpenAI 兼容接入）

运行方式：
    python main.py "帮我初审 data/input/采购合同样例.txt"
    python main.py                      # 不传参则跑默认示例

对应课程章节演示点：
    - 动态路由 + Skill 按需加载/卸载      → 第九章  (route_intent / load_skill)
    - SKILL.md 工业规范 + 渐进披露        → 第七章  (YAML 平台读 / 正文模型读 / reference 按需 read_file)
    - 三大工具体系：内置 + 自定义 + MCP   → 第二章  (VFS 内置 / assess_clause / doc-parser / risk-rule-db)
    - 三层安全：沙箱 + 文件权限           → 第四章  (FilesystemBackend / FilesystemPermission)
"""
import asyncio
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from langchain_openai import ChatOpenAI
from deepagents import create_deep_agent, FilesystemPermission
from deepagents.backends import FilesystemBackend

from skill_package.contract_risk_review.tools import (
    assess_clause,
    parse_document_local,
    query_risk_rule_local,
)
from flow_log import configure_flow_logger, build_flow_callback

BASE = Path(__file__).parent
SKILL_DIR = BASE / "skill_package" / "contract_risk_review"
MCP_DIR = BASE / "mcp"

DEFAULT_REQUEST = "帮我初审 data/input/采购合同样例.txt"


# ---------------------------------------------------------------------------
# ① 模型接入：DeepSeek（OpenAI 兼容）
# ---------------------------------------------------------------------------
def build_model() -> ChatOpenAI:
    return ChatOpenAI(
        base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        model=os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash"),
        api_key=os.getenv("DEEPSEEK_API_KEY"),
        temperature=0,
    )


# ---------------------------------------------------------------------------
# ② Skill 加载：SKILL.md 工业规范 —— YAML 给平台，正文给模型
# ---------------------------------------------------------------------------
def load_skill() -> tuple[str, str]:
    """读取 SKILL.md，分离 YAML Frontmatter 与 Markdown 正文。

    返回 (yaml_config, system_prompt)：
        - yaml_config   → 平台读取：Skill ID/版本/依赖/权限/白名单
        - system_prompt → 模型读取：角色定位 + 主流程 + 约束 + 兜底（渐进披露）
    """
    raw = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    lines = raw.splitlines()
    if lines and lines[0].strip() == "---":
        end = next((i for i, l in enumerate(lines[1:], 1) if l.strip() == "---"), None)
        if end:
            yaml_block = "\n".join(lines[1:end])
            body = "\n".join(lines[end + 1:])
            return yaml_block, body
    return "", raw


# ---------------------------------------------------------------------------
# ③ 安全体系：沙箱边界 + 文件读写权限（第四章）
# ---------------------------------------------------------------------------
def build_permissions() -> list:
    """文件权限：input/reference 只读，output 只写。

    注意：deepagents 权限规则按声明顺序 first-match-wins，未命中任何规则默认放行。
    因此这里只写 allow 规则即可保证演示稳定；如需「最小权限 + 兜底全拒」，
    取消最后一行 deny-all 的注释作为强化项。
    """
    return [
        FilesystemPermission(
            operations=["read"], paths=["/data/input/**"], mode="allow"
        ),
        FilesystemPermission(
            operations=["read"],
            paths=["/skill_package/contract_risk_review/reference/**"],
            mode="allow",
        ),
        FilesystemPermission(
            operations=["write"], paths=["/data/output/**"], mode="allow"
        ),
        # ---- 强化项：最小权限兜底（如出现误伤可移除）----
        # FilesystemPermission(operations=["read", "write"], paths=["/**"], mode="deny"),
    ]


# ---------------------------------------------------------------------------
# ④ 动态路由：按意图按需加载 Skill
# ---------------------------------------------------------------------------
def route_intent(text: str) -> str:
    """识别用户意图，命中合同审核场景则路由到业务 Skill，否则走普通对话。"""
    triggers = ("初审", "审核", "风险", "合同")
    return "contract-risk-review" if any(t in text for t in triggers) else "chat"


# ---------------------------------------------------------------------------
# ⑤ 装配 Agent 并执行完整闭环
# ---------------------------------------------------------------------------
async def _build_and_run(model, backend, tools, system_prompt, request, progress=None, callbacks=None):
    agent = create_deep_agent(
        model=model,
        system_prompt=system_prompt,   # SKILL.md 正文（渐进披露：reference 文件由 Agent 按需 read_file）
        tools=tools,                   # 自定义 + MCP；内置 VFS 六大指令自动附带
        backend=backend,               # 沙箱边界：Agent 只能在本项目目录内作业
        permissions=build_permissions(),
    )
    if progress:
        progress("Agent 装配完成，开始分步执行主流程")
    # callbacks：FlowCallback 把每次模型/工具调用实时打印到控制台并落盘 flow.log
    config = {"callbacks": list(callbacks)} if callbacks else None
    # MCP 工具为异步 StructuredTool，必须用 ainvoke 异步执行
    result = await agent.ainvoke(
        {"messages": [{"role": "user", "content": request}]},
        config=config,
    )
    if progress:
        progress("主流程执行完成，正在整理报告")
    return result


def mcp_config() -> dict:
    """两个 MCP 服务的 stdio 启动配置（doc-parser / risk-rule-db）。"""
    return {
        "doc-parser": {
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(MCP_DIR / "doc_parser_server.py")],
        },
        "risk-rule-db": {
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(MCP_DIR / "risk_db_server.py")],
        },
    }


async def build_mcp_tools() -> tuple[list, object]:
    """构建并返回 (MCP 工具列表, MCP client)。

    供 Web 端启动时调用一次、全局复用，避免每次请求重复拉起 MCP 进程。
    """
    from langchain_mcp_adapters.client import MultiServerMCPClient

    client = MultiServerMCPClient(mcp_config())
    return await client.get_tools(), client


async def run_contract_review(request: str, progress=None, tools_override=None, callbacks=None) -> dict:
    """挂载合同初审 Skill：装配工具 → 运行 → 返回结果。

    - progress:       可选回调 progress(step_text)，向前端推送执行进度
    - tools_override: 外部注入的工具池（如 Web 启动时构建并复用的 MCP 工具）；
                      不传则本函数自行构建（MCP 优先，失败降级本地）
    - callbacks:      可选 LangChain 回调列表（如 FlowCallback，把调用轨迹打印/落盘）
    """
    logger = configure_flow_logger()
    yaml_cfg, system_prompt = load_skill()
    if progress:
        progress("加载 SKILL.md 与风控规则库")
    logger.info("已加载 SKILL.md，YAML 配置：%s", yaml_cfg.splitlines()[0])

    model = build_model()
    # virtual_mode=True：禁止绝对路径与 '..' 越出 root_dir，保证沙箱隔离
    backend = FilesystemBackend(root_dir=str(BASE), virtual_mode=True)

    # 外部工具池：直接复用（Web 场景，避免重复拉 MCP 进程）
    if tools_override is not None:
        if progress:
            progress("工具池就绪（MCP 服务已连接）")
        return await _build_and_run(
            model, backend, list(tools_override), system_prompt, request, progress, callbacks
        )

    # 自行构建：MCP 优先，失败降级本地兜底工具
    tools = [assess_clause]   # 自定义工具
    try:
        from langchain_mcp_adapters.client import MultiServerMCPClient

        if progress:
            progress("正在接入 MCP 服务（doc-parser / risk-rule-db）…")
        client = MultiServerMCPClient(mcp_config())
        tools.extend(await client.get_tools())
        logger.info("MCP 接入成功：doc-parser / risk-rule-db")
        return await _build_and_run(model, backend, tools, system_prompt, request, progress, callbacks)
    except Exception as exc:  # noqa: BLE001 —— 兜底机制演示
        logger.warning("MCP 接入失败，降级本地工具：%s", exc)
        tools += [parse_document_local, query_risk_rule_local]
        return await _build_and_run(model, backend, tools, system_prompt, request, progress, callbacks)


async def chat(request: str, callbacks=None):
    """普通对话：未命中业务 Skill，只走基础模型，不挂载任何工具。"""
    model = build_model()
    config = {"callbacks": list(callbacks)} if callbacks else None
    resp = await model.ainvoke(request, config=config)
    return resp.content


def _extract_final_text(result: dict) -> str:
    messages = result.get("messages", [])
    last = messages[-1] if messages else None
    content = getattr(last, "content", str(last))
    if isinstance(content, list):  # LangChain 内容块列表
        content = "\n".join(
            c.get("text", str(c)) for c in content if isinstance(c, dict)
        )
    return str(content)


def parse_cli_args(argv: list[str]) -> tuple[str, bool]:
    """解析命令行参数：`python main.py [--verbose] "指令"`。

    返回 (request, verbose)。--verbose 等价于设置 FLOW_LOG_LEVEL=DEBUG，
    会额外打印每次 LLM 请求/响应全文。
    """
    verbose = False
    args = []
    for a in argv[1:]:
        if a in ("--verbose", "-v"):
            verbose = True
        else:
            args.append(a)
    request = args[0] if args else DEFAULT_REQUEST
    return request, verbose


async def main():
    request, verbose = parse_cli_args(sys.argv)
    if verbose:
        os.environ["FLOW_LOG_LEVEL"] = "DEBUG"  # 优先于 .env，仅本次运行生效
    logger = configure_flow_logger()
    callback = build_flow_callback(logger)

    logger.info(f"[用户输入] {request}")
    intent = route_intent(request)
    logger.info(f"[路由] 意图识别 → {intent}")

    if intent == "contract-risk-review":
        logger.info("[加载] 按需挂载 Skill: contract-risk-review（工具 + 权限 + 工作流）")
        result = await run_contract_review(request, callbacks=[callback])
        logger.info("=" * 60)
        logger.info("[Agent 最终输出]")
        logger.info(_extract_final_text(result))
        logger.info("=" * 60)
        logger.info("[卸载] Skill 已卸载，MCP 会话已释放，沙箱已回收")
        logger.info("[报告] 请检查 data/output/ 目录，报告已按合同文件名独立命名（如《采购合同样例_风险初审报告.md》）")
    else:
        logger.info("[普通对话] 未命中业务 Skill，走基础模型")
        logger.info(await chat(request, callbacks=[callback]))


if __name__ == "__main__":
    asyncio.run(main())
