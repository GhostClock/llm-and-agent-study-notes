"""企业文档解析系统 —— MCP 服务（stdio）【第二章 · MCP 工具接入】

演示：把「企业文档解析能力」封装为标准 MCP 服务，Agent 无需重复开发适配代码，
一次封装、统一接入调用。运行方式由 main.py 通过 langchain-mcp-adapters 自动拉起。

日志：默认 INFO，会在调用端控制台打印 MCP 协议流量
（Processing request of type ListToolsRequest / CallToolRequest 等）；
可用环境变量 MCP_LOG_LEVEL 调整（如 DEBUG / WARNING）。
"""
import logging
import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("doc-parser")


@mcp.tool()
def parse_document(path: str) -> str:
    """解析合同文档为纯文本。支持 .txt/.md；.docx/.pdf 在演示环境中以纯文本直读模拟。"""
    p = Path(path)
    if not p.exists():
        return f"错误：文件不存在 {path}"
    return p.read_text(encoding="utf-8", errors="ignore")


if __name__ == "__main__":
    _mcp_level = os.getenv("MCP_LOG_LEVEL", "INFO").upper()
    logging.basicConfig(level=getattr(logging, _mcp_level, logging.INFO))
    logging.getLogger("mcp.server.lowlevel.server").setLevel(getattr(logging, _mcp_level, logging.INFO))
    mcp.run(transport="stdio")
