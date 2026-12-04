from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
load_dotenv()
from langchain_core.tools import tool
from langgraph.store.memory import InMemoryStore
import os

doc_store = InMemoryStore()

# 为两个不同的用户（ID "1" 和 "2"）分别存储了一条关于 FooBar 公司的文档
namespace = ("documents", "1")  # user ID
doc_store.put(
    namespace, "doc_0", {"doc": "FooBar公司刚刚筹集了10亿美元!"}
)
namespace = ("documents", "2")  # user ID
doc_store.put(namespace, "doc_1", {"doc": "FooBar公司成立于2019年"})

from langgraph.store.base import BaseStore
from langchain_core.runnables import RunnableConfig
from langgraph.prebuilt import InjectedStore
from typing_extensions import Annotated
from typing import List, Tuple
from langchain_core.documents import Document
from langgraph.prebuilt import ToolNode, create_react_agent

@tool
def get_context(
    question: str,
    config: RunnableConfig, # 参数1：注入运行时配置
    store: Annotated[BaseStore, InjectedStore()], # 参数2：注入文档存储
) -> Tuple[str, List[Document]]:
    """获取回答问题的相关背景."""
    # 从运行时配置中获取 user_id
    user_id = config.get("configurable", {}).get("user_id")
    # 从注入的 store 中根据 user_id 搜索文档
    docs = [item.value["doc"] for item in store.search(("documents", user_id))]
    return "\n\n".join(doc for doc in docs) # 返回拼接后的文档字符串

print(get_context.tool_call_schema.model_json_schema())

# 创建 ReAct Agent 图并传递存储
tools = [get_context]
model = ChatOpenAI(
    model_name="deepseek-v3",
    api_key=os.getenv("DASHSCOPE_API_KEY"),
    base_url=os.getenv("API_BASE_URL"),
    temperature=0
)
# ToolNode 会处理 InjectedStore 和 RunnableConfig 的注入
tool_node = ToolNode(tools)

checkpointer = MemorySaver()
# 注意:我们需要将我们的存储传递给“create_agent ”,以确保我们的graph知道它
graph = create_agent(model, tools, checkpointer=checkpointer, store=doc_store)

# 第一次调用 (user_id="1")
messages = [{"type": "user", "content": "关于FooBar有什么最新消息"}]
config = {"configurable": {"thread_id": "1", "user_id": "1"}}
for chunk in graph.stream({"messages": messages}, config, stream_mode="values"):
    chunk["messages"][-1].pretty_print()

print('#############')

# 第二次调用 (user_id="2")
messages = [{"type": "user", "content": "关于FooBar有什么最新消息"}]
config = {"configurable": {"thread_id": "2", "user_id": "2"}}
for chunk in graph.stream({"messages": messages}, config, stream_mode="values"):
    chunk["messages"][-1].pretty_print()