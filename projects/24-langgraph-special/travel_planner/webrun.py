import os

import gradio as gr
from graph.graph import init_app
from utils.helper import save_chat_history, get_thread_id
from langchain_core.messages import HumanMessage
import warnings
from langchain_core._api.beta_decorator import LangChainBetaWarning
from dotenv import load_dotenv, find_dotenv
warnings.filterwarnings("ignore", category=LangChainBetaWarning)

_ = load_dotenv(find_dotenv())

app = init_app(model_name=os.getenv("MODEL_NAME"))
thread_id = get_thread_id()
print('thread_id:',thread_id)
config = {"configurable": {"thread_id": thread_id}}

async def process_message(user_message, chatbot_history, debug_history):
    chatbot_history.append((user_message, None))  # User message without label
    formatted_user_message = HumanMessage(content=user_message)
    print('formatted_user_message:',formatted_user_message)

    async for event in app.astream_events({"messages": formatted_user_message}, config=config, version="v1"):
        kind = event["event"]
        if kind == "on_chat_model_stream":
            content = event["data"]["chunk"].content
            if content:
                # Update the last message for the AI incrementally
                if chatbot_history and chatbot_history[-1][1] is not None:
                    chatbot_history[-1] = (chatbot_history[-1][0], chatbot_history[-1][1] + content)
                    print('chatbot_history1：',chatbot_history)
                else:
                    chatbot_history[-1] = (chatbot_history[-1][0], content)  # Add the first chunk
                yield chatbot_history, debug_history  # Ensure streaming updates
        elif kind == "on_tool_start":
            debug_history += f"Starting tool: {event['name']} with inputs: {event['data'].get('input')}\n"
            print('debug_history2:',debug_history)
            yield chatbot_history, debug_history  # Stream tool start info
        elif kind == "on_tool_end":
            debug_history += f"Done tool: {event['name']}\nTool output: {event['data'].get('output')}\n--\n"
            print('debug_history3:',debug_history)
            yield chatbot_history, debug_history  # Stream tool end info

def clear_input():
    return ""

def start_gradio():
    with gr.Blocks() as demo:
        gr.Markdown("# 基于Langgraph的旅游规划助手")
        with gr.Row(equal_height=True) as chat_interface:
            chat_interface.elem_classes = ["full-height"]
            # Left column for debug info -- 左边DebugInfo窗口
            with gr.Column(scale=1):
                debug_info = gr.Textbox(
                    label="Debug Info",
                    lines=30,
                    interactive=False,
                    elem_id="debug-info"
                )

            # Right column for chat interface -- 右边Chat界面窗口
            with gr.Column(scale=3):
                chatbot = gr.Chatbot(
                    label="User-AI Chat",
                    show_label=False,
                    elem_id="chatbot"
                )
                # User input textbox -- 用户输入文本框
                user_input = gr.Textbox(
                    label="Your message",
                    placeholder="Type your message here",
                    lines=3,
                    max_lines=5,
                    show_label=False,
                    elem_id="user-input"
                )

                submit_click = gr.Button("Send")  # Submit function for message input -- 提交按钮
        """
        process_message 执行click事件之后，调用该函数
        [user_input, chatbot, debug_info] -- 改函数需要传入的输入参数
        [chatbot, debug_info] -- 该函数需要返回的结果   
        """
        # 提交按钮点击事件
        def submit_action():
            return process_message, [user_input, chatbot, debug_info], [chatbot, debug_info]
        # 提交按钮点击事件
        submit_click.click(*submit_action()).then(
            clear_input, None, user_input
        )
        # 用户输入提交事件
        user_input.submit(*submit_action()).then(
            clear_input, None, user_input
        )
    # Launch the Gradio interface -- 启动Gradio界面
    demo.launch()

# 程序主入口
if __name__ == "__main__":
    start_gradio()


"""
groovy


"""