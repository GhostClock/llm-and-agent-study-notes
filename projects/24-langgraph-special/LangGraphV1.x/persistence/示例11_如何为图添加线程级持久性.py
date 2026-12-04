from langchain_openai import ChatOpenAI
import os
from dotenv import load_dotenv
from langgraph.checkpoint.memory import MemorySaver
load_dotenv()
model = ChatOpenAI(
    model_name="deepseek-v3",
    api_key=os.getenv("DASHSCOPE_API_KEY"),
    base_url=os.getenv("API_BASE_URL")
)

from langgraph.graph import StateGraph, MessagesState, START
def call_model(state: MessagesState):
    response = model.invoke(state["messages"])
    return {"messages": response}


builder = StateGraph(MessagesState)
builder.add_node("call_model", call_model)
builder.add_edge(START, "call_model")


memory = MemorySaver()

graph = builder.compile(checkpointer=memory)

config = {"configurable": {"thread_id": "1"}}


input_message = {"role": "user", "content": "你好，我是云帆"}
for chunk in graph.stream({"messages": [input_message]}, config, stream_mode="values"):
    chunk["messages"][-1].pretty_print()

#下面开始了新的一次graph的执行，但是启用了线程级持久性，因此会从存储中加载上次的记忆
input_message = {"role": "user", "content": "我的名字是什么?"}
# for chunk in graph.stream({"messages": [input_message]},{"configurable": {"thread_id": "2"}},stream_mode="values",):
for chunk in graph.stream({"messages": [input_message]},{"configurable": {"thread_id": "1"}},stream_mode="values",):
    chunk["messages"][-1].pretty_print()