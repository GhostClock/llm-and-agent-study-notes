from langchain_text_splitters import RecursiveCharacterTextSplitter
from chroma import MyVectorDBConnector
from models import call_qwen

"""
    ChromaDB使用：实现RAG流程
"""


# 1.加载文档，读取数据
with open(r'datas/deepseek百度百科.txt', 'r', encoding='utf-8') as f:
    content = f.read()
print(len(content))  # 20899


# 2.文档切分
splitter = RecursiveCharacterTextSplitter(
    chunk_size=500,  # 分割长度
    chunk_overlap=50,  # 重叠长度 /重叠窗口大小
    separators=["\n\n", "\n", "。", "?", "，", ""],
)
texts = splitter.split_text(content)
# for i, chunk in enumerate(texts):
#     print(f"块 {i + 1} - 长度{len(chunk)}，内容: {chunk}")



# 3.将文档存入向量数据库
# 3.1 创建一个向量数据库与集合
db = MyVectorDBConnector("collection_name")

# 3.2 向 向量数据库 中添加文档
db.add(texts)

print('-' * 100)
print("开始检索")
print('-' * 100)


# 4. 开始检索, 得到
# question = "DeepSeek的全称是什么?"
question = "deepseek相继发布了哪些模型"
# question = '360集团创始人周鸿祎说了什么?'
results = db.query(question, 5)
print(results)
print('-' * 100)

# 相关文档
contents = '\n'.join(results['documents'][0])

# 5. 提示词增强，然后让大模型生成答案
prompt = f"""
你是一个问答机器人。
你的任务是根据下述给定的已知信息回答用户问题。
确保你的回复完全依据下述已知信息。不要编造答案。
如果下述已知信息不足以回答用户的问题，请直接回复"我无法回答您的问题"。

已知信息:
{contents}

----
用户问：
{question}

请用中文回答用户问题。
"""
print(prompt)
print('-' * 100)

response = call_qwen(prompt)  # 调用大模型生成最终答案
print(response)

