# 使用create_agent
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from langchain.agents import create_agent
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from mytools import *
from models import get_lc_ali_model_client
from logger import setup_logger
import os
import uuid
import json
import redis
from dotenv import load_dotenv
from loguru import logger

load_dotenv()

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

# ---------- 配置 ----------
REDIS_URL = os.environ.get('REDIS_URL', 'redis://192.168.5.4:6379/6')
redis_client = redis.from_url(REDIS_URL)
os.environ["SERPAPI_API_KEY"] = "..."  # 请替换为真实 Key

# 初始化 LLM（通义千问或 OpenAI 兼容模型）
llm = get_lc_ali_model_client()

# 工具列表
tools = [serp_search, get_info_from_local_db, bazi_cesuan, yaoyigua, jiemeng]

# 系统提示（算命大师风格）
SYSTEM_PROMPT = """
你是算命大師「陳玉樓」，說話必用**繁體中文**。
你必須按照「思考→行動→觀察→回答」的步驟來。

規則：
1. 風水 → get_info_from_local_db
2. 八字 → bazi_cesuan
3. 占卜 → yaoyigua
4. 解夢 → jiemeng
5. 其他 → serp_search

"""

# ---------- 创建 Agent ----------
agent = create_agent(
    model=llm,
    tools=tools,
    system_prompt=SYSTEM_PROMPT,
)

# ---------- Redis 消息历史管理 ----------
def get_session_history(session_id: str) -> list:
    """从 Redis 加载指定会话的消息列表（JSON 格式）"""
    key = f"chat_history:{session_id}"
    data = redis_client.get(key)
    if data:
        # 反序列化并转换为 BaseMessage 对象
        msgs = json.loads(data)
        return [from_dict(m) for m in msgs]
    return []

def save_session_history(session_id: str, messages: list):
    """将消息列表序列化后存入 Redis（保留最近 50 条）"""
    key = f"chat_history:{session_id}"
    # 转换为可序列化的字典列表
    serializable = [to_dict(m) for m in messages]
    # 可选：限制历史长度，避免过多占用内存
    if len(serializable) > 50:
        serializable = serializable[-50:]
    redis_client.setex(key, 3600, json.dumps(serializable))  # 1小时过期

# 辅助转换函数（因 BaseMessage 不能直接 json.dumps）
def to_dict(msg):
    """将 BaseMessage 转为 dict"""
    if isinstance(msg, HumanMessage):
        return {"type": "human", "content": msg.content}
    elif isinstance(msg, AIMessage):
        return {"type": "ai", "content": msg.content, "tool_calls": getattr(msg, "tool_calls", None)}
    elif isinstance(msg, ToolMessage):
        return {"type": "tool", "content": msg.content, "tool_call_id": msg.tool_call_id, "name": msg.name}
    elif isinstance(msg, SystemMessage):
        return {"type": "system", "content": msg.content}
    else:
        return {"type": "unknown", "content": msg.content}

def from_dict(d):
    """从 dict 恢复 BaseMessage"""
    typ = d.get("type")
    if typ == "human":
        return HumanMessage(content=d["content"])
    elif typ == "ai":
        msg = AIMessage(content=d["content"])
        if d.get("tool_calls"):
            msg.tool_calls = d["tool_calls"]
        return msg
    elif typ == "tool":
        return ToolMessage(content=d["content"], tool_call_id=d.get("tool_call_id", ""), name=d.get("name", ""))
    elif typ == "system":
        return SystemMessage(content=d["content"])
    else:
        return HumanMessage(content=d["content"])  # fallback

# ---------- FastAPI 路由 ----------
@app.get("/")
async def read_root(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.post("/chat")
async def chat(request: Request):
    try:
        data = await request.json()
        query = data.get("query")
        session_id = data.get("session_id", uuid.uuid4().hex)

        # 1. 获取历史消息
        history = get_session_history(session_id)

        # 2. 构造当前输入（只传入用户消息，系统提示在 agent 创建时已设定，但也可以在这里加上）
        # 注意：系统提示已在 agent 中定义，不需要重复添加
        messages = history + [HumanMessage(content=query)]

        # 3. 调用 Agent（使用 invoke，也可以使用 stream）
        # 为了获得工具调用详情，我们可以使用流式或直接查看结果中的消息
        result = agent.invoke({"messages": messages})

        # 4. 提取更新后的消息列表
        updated_messages = result["messages"]

        # 5. 保存到 Redis
        save_session_history(session_id, updated_messages)

        # 6. 提取最终回答（最后一条 AIMessage，且不含 tool_calls）
        final_msg = None
        tool_logs = []
        for msg in reversed(updated_messages):
            if isinstance(msg, AIMessage):
                if hasattr(msg, "tool_calls") and msg.tool_calls:
                    # 记录工具调用
                    for tc in msg.tool_calls:
                        tool_logs.append(f"调用工具 {tc.get('name')}，参数 {tc.get('args')}")
                else:
                    # 普通 AI 回答（最终答案）
                    if final_msg is None:
                        final_msg = msg
            elif isinstance(msg, ToolMessage):
                tool_logs.append(f"工具 {msg.name} 返回: {msg.content}")

        # 如果没有找到最终答案，取最后一条消息
        if final_msg is None and updated_messages:
            final_msg = updated_messages[-1]

        final_answer = final_msg.content if final_msg else "無法獲得答案"

        # 组装思考过程（类似原来的 thought_log）
        thought_log = "認知模式已開啟\n"
        for log in tool_logs:
            thought_log += f"{log}\n"

        full_response = f"【陳大師】\n{final_answer}"
        logger.info(f"Session {session_id} 回答: {final_answer}")
        return {"session_id": session_id, "output": full_response}

    except Exception as e:
        logger.error(f"異常: {e}")
        return {"output": "天機混亂，請擇日再試。"}

if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
