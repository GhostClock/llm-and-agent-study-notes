"""
================================================================================
向量数据库封装 (tools/chroma.py) — 详细注释版

【模块作用】
    用 chromadb（一个轻量的本地向量数据库）做文档向量 + 相似度检索。
    本模块对 chromadb 客户端做了一层非常薄的封装，业务层只需要调用：
        db.add_documents(documents, collection_name=...)
        db.query(question, collection_name=..., top_k=...)

【关键概念】
    - 向量（embedding）：把一段文本变成一串浮点数，表示它的语义。
      语义相近的文本，它们的向量在空间里的距离也近。
    - 余弦相似度（cosine）：两个向量的夹角余弦值，越接近 1 越相似。
      本模块在创建 collection 时明确指定使用 cosine 作为相似度算法。
    - collection：chroma 里的"集合"，相当于一个独立的小数据库表。
      一个文档一个 collection，切换文档 = 切换 collection。

【环境依赖】
    - 需要环境变量 DASHSCOPE_API_KEY（阿里云 DashScope 的 API Key），
      因为 embedding 接口走的是 dashscope 的 OpenAI 兼容接口。
    - 向量数据持久化在 my_chroma_data/ 目录下，重启进程数据还在。

【注意事项】
    - 由于 dashscope 的 embedding 接口对单次请求的文本条数有限制，
      get_embeddings() 内部做了 batching（默认 20 条 / 批）。
================================================================================
"""

# chromadb：本地向量数据库
import chromadb

# OpenAI 客户端（这里用作 dashscope 的 OpenAI 兼容入口）
from openai import OpenAI

# uuid：给每个入库的文档块生成唯一 ID，方便后续 delete/update
import uuid

# os：用于读取环境变量（api_key）和拼接路径
import os


class MyVectorDBConnector:
    """
    向量数据库连接器：一个进程内单例即可。

    属性：
        model           —— 使用的 embedding 模型名
        dim             —— 向量维度
        chroma_client   —— chromadb 持久化客户端
        client          —— OpenAI 兼容客户端（用于调 embedding）
        collection      —— 当前操作中的 collection 引用（非持久属性，每次 add/query 都重新赋值）
    """

    def __init__(self, model="qwen3.7-text-embedding", dim=1024):
        """
        初始化数据库连接和 OpenAI 客户端。

        参数：
            model (str): embedding 模型名称，默认 qwen3.7-text-embedding
            dim   (int): 向量维度，需要与所选模型对齐（这里是 1024 维）

        副作用：
            - 创建一个 chromadb.PersistentClient，数据写在 my_chroma_data/
            - 创建一个 OpenAI 客户端，base_url 指向 DashScope 兼容接口
            - max_retries=3 网络抖动时自动重试 3 次
        """
        self.model = model
        self.dim = dim

        # PersistentClient 会把数据写到本地文件系统，进程退出也不丢
        # 传 path 之后，chromadb 会把元数据和向量都序列化到那个目录
        self.chroma_client = chromadb.PersistentClient(path="my_chroma_data")

        # OpenAI 客户端：这里走 DashScope 的 OpenAI 兼容接口，
        # 所以 base_url 跟官方 openai.com 不一样。
        # 注意：必须先把 DASHSCOPE_API_KEY 设到环境变量里。
        self.client = OpenAI(
            api_key=os.getenv("DASHSCOPE_API_KEY"),
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            max_retries=3,  # 网络抖动自动重试 3 次
        )

    def get_embeddings(self, texts, batch_size=20):
        """
        把一组文本批量转成向量。

        参数：
            texts      (list[str] | str): 待向量化的文本；
                                          单个字符串会被自动包成单元素列表。
            batch_size (int): 每批送多少条进 embedding 接口；
                              视模型配额调整，超过上限会报错。

        返回：
            list[list[float]]: 每条文本对应的向量（二维列表）。
        """
        # 兼容单个字符串入参的情况
        if isinstance(texts, str):
            texts = [texts]

        print("批量向量化", len(texts))

        all_embeddings = []
        # 切片循环：每次取 batch_size 条
        for i in range(0, len(texts), batch_size):
            batch_text = texts[i: i + batch_size]
            # embeddings.create() 是 OpenAI 客户端调用 embedding 的方法
            # 指定 dimensions=self.dim 强制输出维度（不同模型默认维度可能不同）
            data = self.client.embeddings.create(
                input=batch_text,
                model=self.model,
                dimensions=self.dim
            ).data
            # 把 OpenAI 返回的 Embedding 对象列表展开成纯数字列表
            all_embeddings.extend([x.embedding for x in data])
        return all_embeddings

    def add_documents(self, documents, collection_name):
        """
        把一组文档块入库到指定的 collection 里。

        参数：
            documents     (list[str]): 文档块文本列表（已经切好）
            collection_name (str):     集合名（通常是文件名通过 @to_pinyin 装饰器转换后的拼音）

        行为：
            - 若该 collection 已存在，则复用；不存在则新建。
            - 每条文档都生成一个唯一的 uuid 作为 ID（后续 delete 需要）。
            - 文本和向量会一起入库，原始文本保留用于在 query 结果里返回。
        """
        # get_or_create_collection 的好处：
        #   - 同名已存在 → 直接拿现成对象；
        #   - 同名不存在 → 新建一个。
        # 同时通过 configuration 指定 hnsw 算法的相似度度量方式为 cosine。
        self.collection = self.chroma_client.get_or_create_collection(
            name=collection_name,
            # cosine 更适合文本语义相似度（忽略向量长度，专注方向）
            configuration={"hnsw": {"space": "cosine"}},
        )

        # 把整批文档一次性 add 进 collection
        #   ids          —— 每条文档一条 uuid，做唯一标识
        #   documents    —— 原始文本（chroma 会保留用于 query 返回）
        #   embeddings   —— 提前算好的向量
        self.collection.add(
            ids=[str(uuid.uuid4()) for _ in documents],
            documents=documents,
            embeddings=self.get_embeddings(documents),
        )

        # 注释掉的 upsert 版本：
        # upsert = update + insert，同 id 会更新，避免重复入库；
        # 当前实现里 ID 永远是新生成的 uuid，所以 add 已经够用。
        # 如果以后想"相同文档不入重复"，可以把 ids 计算逻辑改稳定（hash），
        # 再把 add 替换成 upsert。
        # self.collection.upsert(
        #     ids=[str(uuid.uuid4()) for _ in documents],
        #     documents=documents,
        #     embeddings=self.get_embeddings(documents),
        # )

    def query(self, question, collection_name, top_k=5):
        """
        按相似度检索，返回与问题最相关的 top_k 条文档块。

        参数：
            question       (str): 用户的提问
            collection_name (str): 在哪个 collection 里检索
            top_k           (int): 返回多少条最相关的结果

        返回：
            dict: chroma 的标准结果结构，典型形式：
                {
                    'ids':       [['id1', 'id2', ...]],
                    'documents': [['chunk1', 'chunk2', ...]],
                    'distances': [[...], ...]
                }
                其中 'documents' 是按相似度从高到低排好序的文本列表。
        """
        # 同 add_documents，需要先拿到（可能新建的）collection 对象
        self.collection = self.chroma_client.get_or_create_collection(
            name=collection_name,
            configuration={"hnsw": {"space": "cosine"}},
        )

        # 把问题也转成向量，再用它做近似最近邻（ANN）检索
        results = self.collection.query(
            query_embeddings=self.get_embeddings(question),
            # n_results 就是 top_k：返回多少条最相似的
            n_results=top_k
        )
        print("results:", )
        return results
