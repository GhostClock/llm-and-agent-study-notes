import os
from openai import OpenAI

"""
    使用在线嵌入模型Qwen的embedding模型：
        如何访问嵌入模型以及输出文本的向量表示
"""

# text-embedding-v4、qwen3.7-text-embedding / qwen3.7-text-embedding-flash
def qwen_text_embedding(query, model="qwen3.7-text-embedding-flash", dimensions=1024):

    # 创建 大模型client:
    client = OpenAI(
        api_key=os.getenv("DASHSCOPE_API_KEY"),
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
    )

    data = client.embeddings.create(input=query, model=model, dimensions=dimensions).data
    vector = [x.embedding for x in data]
    return vector



if __name__ == '__main__':
    query = "你好"
    # query = ["你好", '我是Jeff，I am a goodman']

    vector = qwen_text_embedding(query, model="qwen3.7-text-embedding-flash")
    print(vector)
    print("第1句话的向量维度:", len(vector[0]))

