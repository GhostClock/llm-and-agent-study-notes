

import ollama

"""
    使用ollama本地部署的嵌入模型bge-m3
        本地部署模型后，访问嵌入模型以及输出文本的向量表示
"""

query = "你好"
query = ["你好", '我是Jeff，I am a goodman']

import ollama

response = ollama.embed(
    model='bge-m3',
    input=query,
    dimensions=1024
)
print(response.embeddings)
print("维度:",len(response.embeddings[0]))
# print("维度:",len(response.embeddings[1]))

