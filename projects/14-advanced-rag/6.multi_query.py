from langchain_core.load import dumps, loads
from operator import itemgetter
from langchain_classic.retrievers import MultiQueryRetriever
from langchain_community.document_loaders import TextLoader
from langchain_community.vectorstores import Chroma
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableMap, chain
from langchain_ollama import OllamaEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from models import *

# Multi-Query 多路查询

# 获得访问大模型和嵌入模型客户端
# llm, embeddings_model = get_ali_clients()

#使用本地Ollama向量模型
llm = get_ali_model_client()
embeddings_model = OllamaEmbeddings(model="bge-m3")

# 加载文档
loader = TextLoader("deepseek百度百科.txt",encoding="utf-8")
docs = loader.load()

# 创建文档分割器，并分割文档
text_splitter = RecursiveCharacterTextSplitter(chunk_size=600, chunk_overlap=60)
splits = text_splitter.split_documents(docs)

# 创建向量数据库
vectorstore = Chroma.from_documents(documents=splits, 
                                    embedding=embeddings_model)
# 创建检索器
retriever = vectorstore.as_retriever()

# 检索测试
relevant_docs= retriever.invoke('deepseek的应用场景')
# # 查看一下检索到的相关文档的数量：
# print("-" * 60)
# print("检索器检索的文档数量为：",len(relevant_docs))
# print("-" * 60)
# print("检索器检索的文档为：", relevant_docs)
# print("-" * 60)
# # 检索测试-完成
# exit()



# 创建prompt模板、这里以后肯定是和业务有关的提示词。
template = """请根据下面给出的上下文来回答问题:
{context}
问题: {question}
"""

#由模板生成prompt
naive_prompt = ChatPromptTemplate.from_template(template)

# 用来原始的提问
chain1 = RunnableMap({
    "context": lambda x: retriever.invoke(x["question"]),
    "question": lambda x: x["question"]
}) | naive_prompt | llm | StrOutputParser()

print("--------------优化前-------------------")
response = chain1.invoke({"question": "deepseek的应用场景"})
print("没有多路查询前，大模型生成的回答：",response)
# # 以上是没有多路查询时，我们的大模型生成的回答
# exit()


print("--------------开始优化-------------------")

# 使用langchain的MultiQueryRetriever
# 引入日志组件查看llm在原查询的基础上生成的多个查询
import logging
logging.basicConfig()
# 设置获取日志的对象、日志级别
logging.getLogger("langchain_classic.retrievers.multi_query").setLevel(logging.INFO)

# 自定义提示词、用来实现多路查询,生成分解的逻辑，需要结合领域特性来制定。
prompt = ChatPromptTemplate.from_template(
    '''你是一个AI语言模型助手。你的任务是生成5个给定用户问题的不同版本，以从向量中检索相关文档
数据库。通过对用户问题产生多种观点，你的目标是提供帮助用户克服了基于距离的相似性搜索的一些限制。
提供了这些用换行符隔开的可选问题。原始问题: {question}
''')

# MultiQueryRetriever是对查询的优化
retrieval_from_llm = MultiQueryRetriever.from_llm(
    prompt=prompt,  # 使用自定义提示词，不给就会使用默认的提示词
    retriever=retriever,  # 使用的检索器
    llm=llm,  # 使用的大模型
)
#
# unique_docs = retrieval_from_llm.invoke({"question":'deepseek的应用场景'})
# print(unique_docs)
# print(len(unique_docs))

print("--------------优化后-------------------")
template = """请根据下面给出的上下文来回答问题:
{context}
问题: {question}
"""

mulit_prompt = ChatPromptTemplate.from_template(template)

final_rag_chain = (
        {"context": lambda x: retrieval_from_llm.invoke(x["question"]),
     "question": itemgetter("question")}
        | mulit_prompt
        | llm
        | StrOutputParser()
)

question = "deepseek的应用场景"
response = final_rag_chain.invoke({"question":question})
print(response)