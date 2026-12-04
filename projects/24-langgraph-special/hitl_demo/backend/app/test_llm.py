from typing import Literal, Optional

from dotenv import load_dotenv
from langchain_deepseek import ChatDeepSeek
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, MessagesState, START, END
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.checkpoint.memory import MemorySaver
import os
load_dotenv()
model = ChatOpenAI(
    model_name="deepseek-v3",
    api_key=os.getenv("DASHSCOPE_API_KEY"),
    base_url=os.getenv("API_BASE_URL")
)
# model = ChatTongyi(
#     model_name="deepseek-v3",
#     api_key=os.getenv("DASHSCOPE_API_KEY"),
#     base_url=os.getenv("API_BASE_URL")
# )

# model = ChatDeepSeek(
#     model_name="deepseek-chat",
#     api_key=os.getenv("Deepseek_Key"),
#     base_url=os.getenv("DEEPSEEK_URL")
# )
#
try:
    print(model.invoke([HumanMessage(content="你好")]))
except:
    pass

# # --- Graph State Definition ---
# class DraftReviewState(MessagesState):
#     human_request: str
#     human_comment: Optional[str]
#     status: Literal["approved", "feedback"]
#     assistant_response: str
#
#
# # --- Graph Nodes Definition ---
# def assistant_draft(state: DraftReviewState) -> DraftReviewState:
#     user_message = HumanMessage(content=state["human_request"])
#     status = state.get("status", "approved")
#
#     if (status == "feedback" and state.get("human_comment")):
#         human_comment = HumanMessage(content=state["human_comment"])
#
#         system_message = SystemMessage(content=(f"""
#         你是一个人工智能助手，正在修改你以前的草稿。仔细检查用户的反馈，并相应地更新您的回复。
#         处理用户提供的所有意见、纠正或建议。确保修改后的回复充分整合了反馈，提高了清晰度，并解决了提出的任何问题。
#         """))
#
#         messages = [user_message] + state["messages"] + [system_message, human_comment]
#         all_messages = state["messages"] + [human_comment]
#
#     else:
#         system_message = SystemMessage(content=("""
#         你是一个AI助手。你的目标是充分理解和满足用户的需求
#         通过准备一份相关、清晰、有用的回复草案来提出请求。专注于直接、全面地满足用户的需求。
#         在此阶段，不要参考任何之前的人工反馈。
#         """))
#         messages = [system_message, user_message]
#         all_messages = state["messages"]
#
#     response = model.invoke(messages)
#
#     all_messages = all_messages + [response]
#
#     return {
#         **state,
#         "messages": all_messages,
#         "assistant_response": response.content
#     }
#
#
# def human_feedback(state: DraftReviewState):
#     pass
#
#
# def assistant_finalize(state: DraftReviewState) -> DraftReviewState:
#     system_message = """
#     你是人工智能助手。用户已批准您的草稿。仔细地检查你的回复，并对清晰度、语气和完整性进行最终改进。
#     确保准备作为最终答案发表的回应是完美的、专业的。
#     """
#     messages = [system_message] + state["messages"]
#     response = model.invoke(messages)
#
#     all_messages = state['messages'] + [response]
#
#     return {
#         **state,
#         "messages": all_messages,
#         "assistant_response": response.content
#     }
#
#
# # --- Router Function ---
# def feedback_router(state: DraftReviewState) -> str:
#     if state['status'] == 'approved':
#         return 'assistant_finalize'
#     else:
#         return 'assistant_draft'
#
# # --- Graph Construction ---
# builder = StateGraph(DraftReviewState)
#
# # builder.add_node('start', start_node)
# builder.add_node('assistant_draft', assistant_draft)
# builder.add_node('human_feedback', human_feedback)
# builder.add_node('assistant_finalize', assistant_finalize)
#
# builder.add_edge(START, 'assistant_draft')
# builder.add_edge('assistant_draft', 'human_feedback')
# builder.add_conditional_edges('human_feedback', feedback_router, {'assistant_finalize': 'assistant_finalize', 'assistant_draft': 'assistant_draft'})
# builder.add_edge('assistant_finalize', END)
#
# memory = MemorySaver()
# graph = builder.compile(interrupt_before=["human_feedback"], checkpointer=memory)
#
# # --- Exports ---
# __all__ = ["graph", "DraftReviewState"]

from openai import OpenAI
import os

def get_response():
    client = OpenAI(
        api_key=os.getenv("DASHSCOPE_API_KEY"),
        base_url=os.getenv("API_BASE_URL"),
    )
    completion = client.chat.completions.create(
        model="deepseek-v3",
        messages=[{'role': 'system', 'content': 'You are a helpful assistant.'},
                  {'role': 'user', 'content': '你是谁？'}]
        )
    print(completion.model_dump_json())

if __name__ == '__main__':
    get_response()