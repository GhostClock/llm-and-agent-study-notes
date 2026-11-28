"""企业风控规则库 —— MCP 服务（stdio）【第二章 · MCP 工具接入】

演示：把「企业内部风控规则库」封装为 MCP 服务，Agent 跨系统查询企业标准规则，
解决 OA/CRM/ERP/知识库等多系统对接混乱的问题。
数据源与本地 reference/risk_rules.md 共用同一张规则表，保证口径一致。

日志：默认 INFO，会在调用端控制台打印 MCP 协议流量
（Processing request of type ListToolsRequest / CallToolRequest 等）；
可用环境变量 MCP_LOG_LEVEL 调整（如 DEBUG / WARNING）。
"""
import logging
import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("risk-rule-db")

RULES_FILE = (
    Path(__file__).resolve().parent.parent
    / "skill_package" / "contract_risk_review" / "reference" / "risk_rules.md"
)


@mcp.tool()
def query_risk_rule(keyword: str) -> str:
    """按关键词查询企业风控规则库，返回命中的风控规则条目（含等级、说明、修改建议）。"""
    if not RULES_FILE.exists():
        return "规则库文件缺失"
    text = RULES_FILE.read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if keyword in ln]
    return "\n".join(lines) if lines else f"规则库未命中：{keyword}"


if __name__ == "__main__":
    _mcp_level = os.getenv("MCP_LOG_LEVEL", "INFO").upper()
    logging.basicConfig(level=getattr(logging, _mcp_level, logging.INFO))
    logging.getLogger("mcp.server.lowlevel.server").setLevel(getattr(logging, _mcp_level, logging.INFO))
    mcp.run(transport="stdio")
