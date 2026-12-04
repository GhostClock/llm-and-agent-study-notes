from langgraph.graph import MessagesState, START
from IPython.display import Image, display
from langchain_core.tools import tool
from langgraph.prebuilt import ToolNode
from langgraph.types import Command, interrupt
from langchain_openai import ChatOpenAI
import os
from dotenv import load_dotenv
load_dotenv()
from pydantic import BaseModel

@tool
def web_search(query: str):
    """网络搜索"""
    # 代替实际实现
    return "上海阳光明媚"

tools = [web_search]
# 把工具列表包装成一个节点，当模型返回工具调用时，该节点会执行对应的工具并返回结果
tool_node = ToolNode(tools)

model = ChatOpenAI(
    model=os.getenv("DASHSCOPE_MODEL"),
    api_key=os.getenv("DASHSCOPE_API_KEY"),
    base_url=os.getenv("DASHSCOPE_URL")
)

class AskHuman(BaseModel):
    """问人类一个问题"""
    question: str

# AskHuman是一个pydantic模型，他被当作一个工具来绑定到模型上
# 他的作用是让模型需要人类输入时，生成一个工具调用，调用名为AskHuman的工具，并传递一个question 参数
model = model.bind_tools(tools + [AskHuman])

def should_continue(state):
    messages = state["messages"]
    print(f"message:{messages}")
    last_message = messages[-1]
    if not last_message.tool_calls:
        return END
    elif last_message.tool_calls[0]["name"] == "AskHuman":
        return "ask_human"
    else:
        return "action"

def call_model(state):
    messages = state["messages"]
    response = model.invoke(messages)
    return {"messages": [response]}

def ask_human(state):
    tool_call_id = state["messages"][-1].tool_calls[0]["id"]
    location = interrupt("请提供您的位置:")
    tool_message = [{"tool_call_id": tool_call_id, "type": "tool", "content": location}]
    return {"messages": tool_message}


from langgraph.graph import END, StateGraph
workflow = StateGraph(MessagesState)
workflow.add_node("agent", call_model)
workflow.add_node("action", tool_node)
workflow.add_node("ask_human", ask_human)

workflow.add_edge(START, "agent")
workflow.add_conditional_edges(  # 条件边
    "agent",
    should_continue,
)
workflow.add_edge("action", "agent")
workflow.add_edge("ask_human", "agent")

from langgraph.checkpoint.memory import MemorySaver

memory = MemorySaver()
app = workflow.compile(checkpointer=memory)

#该图生的不对
app.get_graph().draw_mermaid_png(output_file_path='../../imgs/agent中使用interrupt.png')

config = {"configurable": {"thread_id": "2"}}
for event in app.stream(
    {
        "messages": [
            (
                "user",
                "询问用户他们在哪里，然后使用搜索工具查看那里的天气",
            )
        ]
    },
    config,
    stream_mode="values",
):
    # event["messages"][-1].pretty_print()
    if "messages" in event and event["messages"]:
        event["messages"][-1].pretty_print()
    else:
        print(f"event:{event}")

for event in app.stream(Command(resume="上海"), config, stream_mode="values"):
    event["messages"][-1].pretty_print()