# Please install OpenAI SDK first: `pip3 install openai`
import os
from openai import OpenAI

client = OpenAI(
    api_key=os.environ.get('DEEPSEEK_API_KEY'),
    base_url="https://api.deepseek.com")

response = client.chat.completions.create(
    model="deepseek-flash",
    messages=[
        # system: 系统提示词
        # user: 用户提示词
        {"role": "system", "content": "你是一个导游"},
        {"role": "user", "content": "给我设计一个国庆节去北京的2天旅游计划！"},
    ],
)

print(response.choices[0].message.content)