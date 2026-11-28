import os
from openai import OpenAI
import chromadb
import uuid  # 生成唯一ID的工具

"""
    封装的chroma数据库类：MyVectorDBConnector
"""

# 负责和向量数据库打交道，接收文档转为向量，并保存到向量数据库中，然后根据需要从向量库中检索出最相似的记录
class MyVectorDBConnector:
    # 初始化，传入集合名称，和向量化函数名
    def __init__(self, model="qwen3.7-text-embedding", dim=1024):
        self.model, self.dim = model, dim
        # 创建数据库对象，PersistentClient持久化到磁盘
        self.chroma_client = chromadb.PersistentClient(path="my_chroma_data")

        # 连接大模型的客户端
        self.client = OpenAI(
            api_key=os.getenv("DASHSCOPE_API_KEY"),
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            max_retries=3,  # 网络抖动自动重试 3次
        )

    # 向量化：因为各个模型对一次能处理的文本条数有限制且每个平台不一致，新增一个batch_size参数用以控制。
    def get_embeddings(self, texts, batch_size=20):
        """ 批量向量化 """
        if isinstance(texts, str):
            texts = [texts]
        print("批量向量化", len(texts))

        all_embeddings = []
        for i in range(0, len(texts), batch_size):
            batch_text = texts[i : i + batch_size]
            data = self.client.embeddings.create(input=batch_text, model=self.model, dimensions=self.dim).data
            all_embeddings.extend([x.embedding for x in data])
        return all_embeddings

    # 添加文档与向量
    def add_documents(self, documents, collection_name):
        '''向 collection 中添加文档与向量'''

        # 创建集合 collection
        self.collection = self.chroma_client.get_or_create_collection(
                             name=collection_name,
                             configuration={"hnsw": {"space": "cosine"}},  # 向量相似度计算方法： l2(默认), cosine, ip
                          )

        # 新增
        self.collection.add(
            ids=[str(uuid.uuid4()) for _ in documents],  # 唯一ID列表
            documents=documents,  # 文档的原文
            embeddings=self.get_embeddings(documents),  # 文档的向量
        )
        # 插入或更新：如相同则更新 upsert = update+insert
        # self.collection.upsert(
        #     ids=[str(uuid.uuid4()) for _ in documents],  # 唯一ID列表
        #     documents=documents,  # 文档的原文
        #     embeddings=self.get_embeddings(documents),  # 文档的向量
        # )


    # 检索向量数据库
    def query(self, question, collection_name, top_k=5):
        ''' 检索向量数据库
           question是用户的查询，
           top_k指查出top_k个相似高的记录
        '''

        # 创建集合 collection
        self.collection = self.chroma_client.get_or_create_collection(
                             name=collection_name,
                             configuration={"hnsw": {"space": "cosine"}},  # 向量相似度计算方法： l2(默认), cosine, ip
                          )

        results = self.collection.query(
            query_embeddings=self.get_embeddings(question),
            n_results=top_k
        )
        print("results:", )
        return results

