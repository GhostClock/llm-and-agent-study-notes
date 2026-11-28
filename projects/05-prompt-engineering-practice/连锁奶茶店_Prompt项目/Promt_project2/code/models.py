
import os
from openai import OpenAI


def call_qwen(system_prompt="", user_prompt=""):
    """调用 Qwen；传入 user_prompt 时使用 system/user 双消息。"""
    client = OpenAI(
        api_key=os.getenv("DASHSCOPE_API_KEY"),
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
    )

    messages = (
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
    )
    response = client.chat.completions.create(
        model="qwen3.8-flash",
        messages=messages,
    )
    print("response.usage.prompt_tokens:", response.usage.prompt_tokens)
    print("response.usage.completion_tokens:", response.usage.completion_tokens)
    print("response.usage.total_tokens:", response.usage.total_tokens)

    return response.choices[0].message.content or ""


if __name__ == '__main__':
    result = call_qwen(user_prompt="你好，你是谁")
    print(result)
