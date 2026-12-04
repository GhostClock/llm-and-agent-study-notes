import os
import uuid
import random
from typing import Annotated, Literal

from dotenv import load_dotenv
from IPython.display import display, Image
from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain_core.tools.base import InjectedToolCallId
from langchain_openai import ChatOpenAI

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import MessagesState, StateGraph, START
from langgraph.prebuilt import create_react_agent, InjectedState
from langgraph.types import Command, interrupt

# --- 环境设置 ---
load_dotenv()
model = ChatOpenAI(
    model_name="deepseek-v3",
    api_key=os.getenv("DASHSCOPE_API_KEY"),
    base_url=os.getenv("API_BASE_URL"),
)

# --- 工具定义 ---
@tool
def get_travel_recommendations():
    """获取旅行目的地推荐"""
    return random.choice(["aruba", "turks and caicos"])

@tool
def get_hotel_recommendations(location: Literal["aruba", "turks and caicos"]):
    """获取特定目的地的酒店推荐。"""
    return {
        "aruba": [
            "The Ritz-Carlton, Aruba (Palm Beach)",
            "Bucuti & Tara Beach Resort (Eagle Beach)"
        ],
        "turks and caicos": ["Grace Bay Club", "COMO Parrot Cay"],
    }[location]

def make_handoff_tool(*, agent_name: str):
    """创建一个可以通过命令返回交接的工具"""
    tool_name = f"transfer_to_{agent_name}"

    @tool(tool_name)
    def handoff_to_agent(
        state: Annotated[dict, InjectedState],
        tool_call_id: Annotated[str, InjectedToolCallId],
    ):
        """向其他代理寻求帮助。"""
        tool_message = {
            "role": "tool",
            "content": f"Successfully transferred to {agent_name}",
            "name": tool_name,
            "tool_call_id": tool_call_id,
        }
        return Command(
            goto=agent_name,
            graph=Command.PARENT,
            update={"messages": state["messages"] + [tool_message]},
        )
    return handoff_to_agent

# --- 智能体定义 ---
travel_advisor_tools = [
    get_travel_recommendations,
    make_handoff_tool(agent_name="hotel_advisor"),
]
travel_advisor = create_agent(
    model,
    travel_advisor_tools,
    system_prompt=(
        "您是一位顶级的旅游专家。您的任务是为用户提供旅行建议。"
    "您可以推荐目的地，也可以在得到地点信息后，推荐当地的活动、景点或美食。"
    "如果您被问到关于酒店的具体问题，请使用 `transfer_to_hotel_advisor` 工具寻求帮助。"
    "在您的最终回复中，绝对不要提及您使用了什么工具，也不要提及任何工具调用的失败或错误。"
    "您的回答应该总是直接、自信且对用户友好，就好像您本来就知道这些信息一样。"
    "在交接给其他专家之前，请先给用户一个清晰的回复，说明您将要寻求帮助。"
    ),
    name="travel_advisor" # 为智能体显式命名，以便在消息中识别
)

hotel_advisor_tools = [
    get_hotel_recommendations,
    make_handoff_tool(agent_name="travel_advisor"),
]
hotel_advisor = create_agent(
    model,
    hotel_advisor_tools,
    system_prompt=(
       "您是一位酒店专家。您的唯一职责是根据给定的地点推荐酒店。 "
        "对于任何其他类型的旅行问题，包括活动、餐厅、航班或目的地选择，您都必须使用 `transfer_to_travel_advisor` 工具。 "
        "绝对不要自己回答这些非酒店问题。在转移前，请先向用户说明您将要寻求帮助。"
    ),
    name="hotel_advisor" # 为智能体显式命名
)


def call_travel_advisor(state: MessagesState) -> Command | dict:
    """调用 travel_advisor 子图。如果它交接，则传递命令；否则，转到 human 节点。"""
    response = travel_advisor.invoke(state)
    # 如果 travel_advisor 决定交接，它会返回一个 Command。我们必须直接传递它。
    if isinstance(response, Command):
        return response
    # 否则，它返回一个包含新消息的字典。我们将其更新并转到 human 节点。
    return Command(update=response, goto="human")

def call_hotel_advisor(state: MessagesState) -> Command | dict:
    """调用 hotel_advisor 子图。如果它交接，则传递命令；否则，转到 human 节点。"""
    response = hotel_advisor.invoke(state)
    if isinstance(response, Command):
        return response
    return Command(update=response, goto="human")

def human_node(state: MessagesState) -> Command:
    """用于收集用户输入的节点。通过检查消息历史来确定将控制权交还给哪个智能体。"""
    # 1. 使用 interrupt() 暂停图的执行，等待用户输入
    user_input = interrupt(value="Ready for user input.")

    # 2. 从消息历史中确定上一个活动的智能体
    last_active_agent = ""
    # 从后往前遍历消息
    for i in range(len(state["messages"]) - 1, -1, -1):
        msg = state["messages"][i]
        # create_react_agent 会给它的 AI 消息添加一个 'name' 字段
        if msg.type == "ai" and msg.name:
            last_active_agent = msg.name
            break
            
    # 如果找不到，就回到初始智能体（作为备用方案）
    if not last_active_agent:
        # 在我们的图中，我们总是从 travel_advisor 开始
        last_active_agent = "travel_advisor" 

    # 3. 构造 Command，更新消息历史，并将控制权交还给上一个活动的智能体
    return Command(
        update={
            "messages": [
                {
                    "role": "human",
                    "content": user_input,
                }
            ]
        },
        goto=last_active_agent,  # 动态地将流程导回正确的智能体
    )

# --- 图的构建 ---
builder = StateGraph(MessagesState)
builder.add_node("travel_advisor", call_travel_advisor)
builder.add_node("hotel_advisor", call_hotel_advisor)
builder.add_node("human", human_node)
builder.add_edge(START, "travel_advisor")
checkpointer = MemorySaver()
graph = builder.compile(checkpointer=checkpointer)


# --- 运行对话 ---
thread_config = {"configurable": {"thread_id": str(uuid.uuid4())}}

inputs = [
    {
        "messages": [
            # 使用 'user' 作为 role，这在 LangChain 中会自动映射到 HumanMessage
            {"role": "user", "content": "我想去加勒比海某个温暖的地方"}
        ]
    },
    Command(
        resume="您能否推荐一个该地区的不错的酒店并告诉我它是哪个地区？"
    ),
    Command(
        resume="我喜欢第一个。你能推荐一些酒店附近可以做的事情吗？"
    ),
]

for idx, user_input in enumerate(inputs):
    print()
    print(f"--- Conversation Turn {idx + 1} ---")
    print()
    if isinstance(user_input, Command):
        print(f"User: {user_input.resume}")
    else:
        # 确保从初始字典中正确打印
        print(f"User: {user_input['messages'][0]['content']}")
    print()
    for update in graph.stream(
        user_input,
        config=thread_config,
        stream_mode="updates",
    ):
        for node_id, value in update.items():
            if isinstance(value, dict) and value.get("messages", []):
                last_message = value["messages"][-1]
                
                # 检查 last_message 是对象还是字典，并相应地获取其角色和内容
                is_ai = False
                content = ""

                if isinstance(last_message, dict):
                    # 如果是字典，通过键来访问
                    if last_message.get("role") == "ai":
                        is_ai = True
                    content = last_message.get("content", "")
                else:
                    # 如果是对象，通过属性来访问
                    if hasattr(last_message, 'type') and last_message.type == "ai":
                        is_ai = True
                    if hasattr(last_message, 'content'):
                        content = last_message.content

                # 只打印有内容的 AI 消息
                if is_ai and content:
                    print(f"{node_id}: {content}")