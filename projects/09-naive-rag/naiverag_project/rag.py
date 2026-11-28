"""
================================================================================
    RAG核心逻辑文件 (rag.py)

    【RAG的工作流程】
    1. 用户上传文档 -> 文档被切分成小块 -> 存入向量数据库
    2. 用户提问 -> 在数据库中搜索相关内容 -> 把相关内容+问题一起给AI -> AI生成答案

    【这个文件的作用】
    1. 处理文档上传：读取文档、切分、存入向量库
    2. 处理用户提问：检索相关内容、构建提示词、调用AI生成答案
================================================================================
"""

# 从function_tools.py导入所有工具函数和类
# 包括：向量数据库类、文档读取函数、AI调用函数等
from tools.function_tools import *
from tools.chroma import MyVectorDBConnector
from tools.models import *
from tools.parse_docx import parse_docx
from tools.structure_aware_chunking import *


# =============================================================================
# 第一部分：文档处理（上传文档到知识库）
# =============================================================================

# 创建一个向量数据库连接对象
db = MyVectorDBConnector()


# 将文档存入向量数据库
@to_pinyin
def save_to_db(filepath, collection_name='collection_name'):
    """
    【参数】
        filepath: 文档的完整路径，比如 "uploads/合同.docx"
        collection_name: 集合名称（知识库的名字），默认是'demo'
    
    【处理流程】
        1. 读取文档内容
        2. 将文档切分成小块（方便检索）
        3. 将小块存入向量数据库
    """
    # 打印分隔线，让日志更清晰
    print('-' * 100)
    print('【文档上传】文件路径:', filepath)
    print('【文档上传】集合名称:', collection_name)
    
    # documents变量用来存储文档内容
    documents = ''

    # Word文档（.docx）
    # 用 lower() 判断，避免 .DOCX 这种大写扩展名漏进来
    if filepath.lower().endswith('.docx'):
        # 调用parse_docx函数读取Word文档
        docx_content = parse_docx(filepath)
        # 分块
        chunks = structure_chunk(docx_content, split_level=3)
        documents = [d['text']  for d in chunks]

    # 检查是否成功读取到内容
    if not documents:
        print('【错误】读取文件内容为空')
        # 把原因写具体，前端会直接把这句话弹给用户
        return {'code': 400, "msg": "解析失败：当前仅支持 .docx 文档"}

    # 将文档内容存入向量数据库
    # db.add_documents() 是向量数据库类的方法
    # 参数1: documents - 文档内容列表（已经被切分成小块）
    # 参数2: collection_name - 要存入哪个集合
    db.add_documents(documents, collection_name=collection_name)
    
    print(f'【成功】文档已存入向量数据库，共 {len(documents)} 个片段')
    return {'code': 200, "msg": "success"}

# =============================================================================
# 第二部分：智能问答（RAG核心流程）
# =============================================================================

@to_pinyin
def rag_chat(question, collection_name='collection_name', top_k=5, history=None):
    """
    【功能】RAG智能问答（支持多轮会话）

    【参数】
        question: 用户的问题
        collection_name: 在哪个知识库中搜索，默认是'demo'
        top_k: 返回最相关的几条结果，默认是5条
        history: 历史消息列表 [{"role": "user"/"assistant", "content": ...}, ...]
                 用于多轮对话时让 AI 理解上下文
    """
    
    print('=' * 100)
    print('【RAG问答】用户问题:', question)
    print('【RAG问答】搜索集合:', collection_name)
    print('=' * 100)
    
    # -------------------------------------------------------------------------
    # 第1步：检索知识库
    # -------------------------------------------------------------------------
    print('\n>>> 第1步：在向量数据库中检索相关内容...')
    
    # 调用向量数据库的search方法进行搜索
    # 参数1: question - 用户的问题
    # 参数2: collection_name - 在哪个集合中搜索
    # 参数3: top_k - 返回最相关的几条结果
    results = db.query(
        question,
        collection_name=collection_name, 
        top_k=top_k
    )
    
    # results是一个字典，包含多个字段：
    # - documents: 检索到的文档内容列表
    # 获取检索到的文档内容
    retrieved_docs = results['documents'][0]
    
    print(f'检索完成，找到 {len(retrieved_docs)} 条相关内容')
    print('-' * 100)

    # -------------------------------------------------------------------------
    # 第2步：构建增强Prompt
    # -------------------------------------------------------------------------
    print('\n>>> 第2步：构建Prompt（提示词）...')
    
    # 将检索到的文档片段用换行符连接成一个字符串
    # 这就是提供给AI的"已知信息"
    info = '\n'.join(retrieved_docs)

    # 历史对话文本（多轮上下文）
    # 只取最近 6 条消息（约 3 轮问答），避免 prompt 过长
    history_text = '（无）'
    if history:
        lines = []
        for msg in history[-6:]:
            role_name = '用户' if msg.get('role') == 'user' else '助手'
            lines.append(f"{role_name}：{msg.get('content', '')}")
        history_text = '\n'.join(lines)

    # 构建完整的Prompt
    # f"""...""" 是Python的f-string，可以在字符串中嵌入变量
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
    
    # 打印Prompt（用于调试，可以看到发给AI的完整内容）
    print('Prompt构建完成:')
    print(prompt)
    print('-' * 100)

    # -------------------------------------------------------------------------
    # 第3步：调用大语言模型生成答案
    # -------------------------------------------------------------------------
    print('\n>>> 第3步：调用AI模型生成答案...')
    
    # 调用call_qwen函数，把Prompt发给AI
    response = call_qwen(prompt)
    
    print('AI回答生成完成')
    print('=' * 100)
    
    # 返回两个值：
    # 1. AI生成的答案
    # 2. 检索到的原始文档片段（用于展示给用户，增加可信度）
    return response, retrieved_docs


if __name__ == '__main__':
    pass
    save_to_db(filepath='uploads/人事管理流程.docx', collection_name='人事管理流程.docx')
    response, retrieved_docs = rag_chat(question="招聘原则", collection_name='人事管理流程.docx')
    print(response)
    print(retrieved_docs)

