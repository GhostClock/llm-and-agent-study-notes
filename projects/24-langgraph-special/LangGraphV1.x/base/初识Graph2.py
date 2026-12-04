import os
from dotenv import load_dotenv
from langchain_core.messages import AnyMessage, HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import StateGraph, START, END
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, Field
from langchain_openai import ChatOpenAI

load_dotenv()

# 2.构建状态类
class State(BaseModel):
    messages: list[AnyMessage] = Field(default_factory=list)

# 1.构建状态图 -- 可以接受哪些数据类型
graph_builder = StateGraph(State)

# 3.定义聊天机器人节点
def chatbot_node(state: State):
    llm = ChatOpenAI(
        model="deepseek-v4-flash",
        api_key=os.getenv("DEEPSEEK_API_KEY"),
        base_url=os.getenv("DEEPSEEK_URL")
    )
    print("聊天机器人节点接收状态：", state.messages)
    print("当前节点接受到的消息数", len(state.messages))
    response = llm.invoke(state.messages)
    print("聊天机器人节点返回结果：", response.content)
    # 关键：返回时必须包含完整的新消息列表 历史+ 用户+ 助手回复
    update_messages = state.messages + [response]
    return {"messages": update_messages}

# 4.将聊天机器人节点添加到状态图中
graph_builder.add_node("chatbot", chatbot_node)

# 5.添加边
# 从开始节点到聊天机器人节点
graph_builder.add_edge(START, "chatbot")
# 从聊天机器人节点到结束节点
graph_builder.add_edge("chatbot", END)

# 设置检查点，使用内存存储
checkpointer = MemorySaver()

# 6.编译状态图
graph = graph_builder.compile(checkpointer=checkpointer)

# config:RunnableConfig = {"configurable": {"thread_id": "1"}}
config = RunnableConfig(configurable={"thread_id": "1"})
# 7.主交互循环
while True:
    try:
        user_input = input("请输入你的问题：")
        if user_input.lower() in ["quit", "exit", "q"]:
            print("Bye!")
            break
        # 手动从检查点获取历史消息
        # 通过get_state获取当前线程的最新状态
        current_state = graph.get_state(config)
        if current_state and current_state.values:
            history_messages = current_state.values.get("messages", [])
        else:
            # 首次对话或者状态为空，历史消息就为空
            history_messages = []

        # 将用户输入转为 LangChain 消息对象
        user_message = HumanMessage(content=user_input)

        # 合并历史消息和当前用户消息，作为本次调用的初始状态
        full_messages = history_messages + [user_message]

        # 调用图，传入合并后的消息列表
        # 注意：chatbot 节点会受到这个完整的列表，并再返回时追加到模型回复
        graph.invoke(State(messages=full_messages), config=config)
    except Exception as e:
        print("发生错误：", e)
        break
