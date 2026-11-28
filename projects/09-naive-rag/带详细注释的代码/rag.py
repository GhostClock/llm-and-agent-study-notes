"""
================================================================================
RAG 核心逻辑文件 (rag.py) — 详细注释版

【什么是 RAG】
    Retrieval-Augmented Generation（检索增强生成）。
    简单说就是：用户提问 → 先在知识库里检索相关片段 → 把片段和问题拼在一起
    喂给大模型 → 大模型根据片段生成答案。
    这样可以让模型回答自己没训练过的、或者企业内部的私有知识。

【本模块提供的两个核心能力】
    1. save_to_db(filepath, collection_name)
        文档入库：读取 docx → 结构化切分 → 向量化 → 写入 chroma 向量库。
    2. rag_chat(question, collection_name, top_k, history)
        多轮问答：在指定 collection 里检索 top_k 条相关片段，
                  拼成 prompt 调通义千问，把回答 + 检索片段返回。

【数据流（自上而下）】
    app.py 上传文档
        └──> save_to_db
                ├── tools.parse_docx.parse_docx        (docx → markdown 文本)
                ├── tools.structure_aware_chunking.*   (markdown → 切块)
                ├── tools.chroma.MyVectorDBConnector   (向量化 + 入库)
        └──> rag_chat
                ├── tools.chroma.MyVectorDBConnector   (检索)
                └── tools.function_tools.call_qwen     (调 LLM 生成答案)

【注意事项】
    - collection_name 中如果有中文，会被 @to_pinyin 装饰器翻译成拼音再去建集合；
      这是 chromadb 对集合名的字符要求（仅 a-zA-Z0-9_-）决定的。
================================================================================
"""

# 依赖导入 —— 这一行 import * 会把 tools/function_tools.py 里所有公开符号
# 暴露到本模块命名空间，最重要的就是 call_qwen（调大模型的函数）。
from tools.function_tools import *

# chroma 向量数据库的封装类
from tools.chroma import MyVectorDBConnector

# models.py 里目前没暴露可被 * 引入的东西，导入它是为了触发里面
# 可能存在的环境变量初始化逻辑（DASHSCOPE_API_KEY 等）
from tools.models import *

# docx 解析函数：把 docx 文件读成一段 Markdown 文本
from tools.parse_docx import parse_docx

# 结构化切分相关工具（heading_pat / structure_chunk / ...），
# 上面的 * 会把它们全部暴露给本模块
from tools.structure_aware_chunking import *


# =============================================================================
# 一、模块加载时即创建一个全局向量数据库连接
# =============================================================================
# MyVectorDBConnector 内部会读环境变量 DASHSCOPE_API_KEY 来初始化 OpenAI SDK 客户端，
# 并实例化 chromadb.PersistentClient（数据落盘到 my_chroma_data/）。
# 这里 db 是模块级单例，整个进程共用一个，避免每次调用都新建连接。
db = MyVectorDBConnector()


# =============================================================================
# 二、文档入库：save_to_db
# =============================================================================

# @to_pinyin 是 tools/function_tools.py 里定义的装饰器。
# 它会在函数执行**前**把传入的 collection_name（中文文件名）转成拼音 +
# 清洗成合法的 chromadb 集合名，然后再调用真正的 save_to_db。
# 这一层把"中文名 → 拼音"的脏活剥出来，业务函数本身只关心业务逻辑。
@to_pinyin
def save_to_db(filepath, collection_name='collection_name'):
    """
    把一个 docx 文档解析、切分、入库到向量数据库。

    参数：
        filepath        —— 待入库文档的完整磁盘路径
        collection_name —— 集合名（中文文件名经过装饰器处理后会变成拼音）

    返回：
        dict —— {'code': int, 'msg': str}
               code=200 表示成功；code=400 表示失败（前端会把 msg 直接弹给用户）。
    """
    # ---------- 控制台日志头（横线 + 关键信息） ----------
    print('-' * 100)
    print('【文档上传】文件路径:', filepath)
    print('【文档上传】集合名称:', collection_name)

    # 用来装所有切分后的小段落
    documents = []

    # ---------- 按扩展名分支解析 ----------
    if filepath.lower().endswith('.docx'):
        # 用 parse_docx 把 docx → markdown 文本
        docx_content = parse_docx(filepath)
        # 用结构化切分器切成可入库的块，split_level=3 表示按 3 级及以上的标题开始切
        chunks = structure_chunk(docx_content, split_level=3)
        # 只取每块的 'text' 字段，丢掉元信息
        documents = [d['text'] for d in chunks]

    # 兜底分支：其它扩展名尚未实现
    # （如果以后加 PDF，可以模仿 docx 这一支写一个 elif）

    # ---------- 校验 ----------
    if not documents:
        print('【错误】读取文件内容为空')
        # 把失败原因尽量写得具体，前端会直接把这句话弹给用户
        return {'code': 400, "msg": "解析失败：当前仅支持 .docx 文档"}

    # ---------- 入库 ----------
    # db.add_documents() 内部会：
    #   1. 用 collection_name get_or_create 一个 collection
    #   2. 把 documents 批量走 embedding 接口转成向量
    #   3. 写入 chroma 的持久化存储
    db.add_documents(documents, collection_name=collection_name)

    print(f'【成功】文档已存入向量数据库，共 {len(documents)} 个片段')
    return {'code': 200, "msg": "success"}


# =============================================================================
# 三、智能问答：rag_chat
# =============================================================================

# 同样用 to_pinyin 装饰器处理中文集合名
@to_pinyin
def rag_chat(question, collection_name='collection_name', top_k=5, history=None):
    """
    RAG 多轮问答的完整流程：
        1. 在向量库里检索与 question 最相关的 top_k 条片段；
        2. 把检索片段 + 历史对话 + 用户当前问题 拼成一个 prompt；
        3. 调通义千问生成答案并返回。

    参数：
        question         —— 用户当前提问
        collection_name  —— 在哪个知识库（集合）里检索
        top_k            —— 返回最相似的 K 条结果，默认 5
        history          —— 历史消息列表，格式为
                          [{"role": "user"/"assistant", "content": "...", ...}, ...]
                          用于让模型理解上下文（多轮对话）

    返回：
        (response: str, retrieved_docs: list[str])
            response      —— 大模型生成的答案
            retrieved_docs —— 检索到的原始片段（用于前端展示"参考来源"）
    """

    print('=' * 100)
    print('【RAG 问答】用户问题:', question)
    print('【RAG 问答】搜索集合:', collection_name)
    print('=' * 100)

    # -------------------------------------------------------------------------
    # 第 1 步：在向量数据库里检索相关内容
    # -------------------------------------------------------------------------
    print('\n>>> 第 1 步：在向量数据库中检索相关内容...')

    # db.query 返回 chroma 的标准结果结构，形如：
    # {
    #   'ids':       [['id1', 'id2', ...]],
    #   'documents': [['chunk1', 'chunk2', ...]],
    #   'distances': [[...], ...]
    # }
    results = db.query(
        question,
        collection_name=collection_name,
        top_k=top_k
    )

    # 我们只要 documents 字段；取第一个元素是因为 chroma 始终返回二维
    # （外层对应「每个 question」，这里永远只有一个）
    retrieved_docs = results['documents'][0]

    print(f'检索完成，找到 {len(retrieved_docs)} 条相关内容')
    print('-' * 100)

    # -------------------------------------------------------------------------
    # 第 2 步：构造 Prompt
    # -------------------------------------------------------------------------
    print('\n>>> 第 2 步：构建 Prompt（提示词）...')

    # 多个文档片段用换行拼起来，作为给模型的"已知信息"
    info = '\n'.join(retrieved_docs)

    # 历史对话文本：只取最近 6 条，避免 prompt 太长耗 token
    # （典型做法是「最近 3 轮」问答）
    history_text = '（无）'
    if history:
        lines = []
        for msg in history[-6:]:
            # 根据角色显示「用户」或「助手」
            role_name = '用户' if msg.get('role') == 'user' else '助手'
            lines.append(f"{role_name}：{msg.get('content', '')}")
        history_text = '\n'.join(lines)

    # 使用 f-string 拼出最终的 Prompt：
    #   - 明确告诉模型「只依据下列已知信息回答，不要编造」；
    #   - 资料不够时输出「无法回答」即可；
    #   - 历史对话只用于理解上下文，不要重复回答；
    #   - 要求用中文回答。
    prompt = f"""
你是一个专业的企业知识库问答助手。
你的任务是根据下述给定的已知信息回答用户问题。
请确保你的回复完全依据下述已知信息，不要编造答案。
如果下述已知信息不足以回答用户的问题，请直接回复"根据现有资料，我无法回答您的问题"。

【历史对话】（仅供理解上下文，不要重复回答其中的内容）:
{history_text}

【已知信息】:
{info}

================================================================================
【用户问题】：
{question}
================================================================================

请用中文回答用户问题，回答要简洁明了。
"""

    # 把构造好的 prompt 打印出来，方便调试时确认发出去的内容
    print('Prompt 构建完成:')
    print(prompt)
    print('-' * 100)

    # -------------------------------------------------------------------------
    # 第 3 步：调用大语言模型生成答案
    # -------------------------------------------------------------------------
    print('\n>>> 第 3 步：调用 AI 模型生成答案...')

    # call_qwen 是 tools/function_tools.py 里定义的工具函数，
    # 内部走 OpenAI 兼容接口（阿里云 DashScope）调用 qwen3.8-flash。
    response = call_qwen(prompt)

    print('AI 回答生成完成')
    print('=' * 100)

    # 返回两个值：
    #   1. AI 的答案（给用户看）；
    #   2. 检索到的原始片段（前端可以折叠展示，让用户知道 AI 是基于哪些资料回答的）。
    return response, retrieved_docs


# =============================================================================
# 四、模块直接运行入口（手工调试用）
# =============================================================================
if __name__ == '__main__':
    """
    当直接 `python rag.py` 时执行，方便开发期间快速跑一遍入库 + 问答：
        python rag.py
    """
    # 入库一份人事管理流程文档（需要先放到 uploads/ 目录下）
    save_to_db(filepath='uploads/人事管理流程.docx', collection_name='人事管理流程.docx')

    # 用同一个集合问个问题，把答案和检索片段打印出来
    response, retrieved_docs = rag_chat(
        question="招聘原则", collection_name='人事管理流程.docx'
    )
    print(response)
    print(retrieved_docs)
