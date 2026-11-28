import os
import shutil
import sys
import asyncio, httpx
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain.agents import create_agent
from langchain.tools import tool
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

load_dotenv()

api_key = os.getenv("DASHSCOPE_API_KEY")
if not api_key:
    raise ValueError("请在 .env 中设置 DASHSCOPE_API_KEY")

# ---------- 创建 LLM ----------
llm = ChatOpenAI(
    model="qwen-plus",          # 可换 gpt-4o / deepseek-chat
    api_key=api_key,
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
    temperature=0,
    http_client=httpx.Client(trust_env=False, timeout=60.0),
)

# ---------- MCP 客户端封装 ----------
async def call_mcp_tool(tool_name: str, arguments: dict) -> str:
    """异步调用 MCP Server"""
    server_params = StdioServerParameters(
        command=shutil.which("node") or "node",
        args=[str("./build/index.js")],
        cwd=str("./12306-mcp"),
        env={**os.environ}
    )
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            _result = await session.call_tool(tool_name, arguments=arguments)
            if _result.content and hasattr(_result.content[0], "text"):
                return _result.content[0].text
            return str(_result.content)

def sync_call_mcp(tool_name: str, arguments: dict) -> str:
    """同步包装器，供 LangChain 工具调用（每次调用启动新子进程）"""
    return asyncio.run(call_mcp_tool(tool_name, arguments))

# 查询车站代码
@tool
def query_station_code(station_name: str) -> str:
    """查询车站代码
    参数 station_name 为车站名称
    返回车站代码，如 "SHH"
    """
    station_code = sync_call_mcp("get-station-code-by-city", {"stationName": station_name})
    print(f"车站名称: {station_name}=车站代码: {station_code}")
    return station_code

# 查询12306余票信息
@tool
def query_ticket_info(date: str, from_station: str, to_station: str):
    """使用日期和车站代码查询12306余票信息
    参数 date 为日期，格式为 YYYY-MM-DD
    参数 fromStation 为出发站车站代码
    参数 toStation 为到达站车站代码
    获取车站代码需要使用 query_station_code 工具
    """
    _result = sync_call_mcp("get-tickets", {"date": date, "fromStation": from_station, "toStation": to_station})
    return _result

tools = [query_station_code, query_ticket_info]

# ---------- 使用 create_agent 直接创建智能体 ----------
agent = create_agent(
    model=llm,
    tools=tools,
    system_prompt="你是一位火车票查询助手。请根据用户需求，精准调用对应的工具来获取车票信息。"
)

if __name__ == '__main__':
    query = "帮我查询一下后天从深圳到雁荡山的二等座的车票消息"
    result = agent.invoke({
        "messages": [
            {"role": "user", "content": query}
        ]
    })

    print("\n" + "=" * 50)
    # 最终回答在 messages 列表的最后一条中
    print("最终回答:\n", result["messages"][-1].content)