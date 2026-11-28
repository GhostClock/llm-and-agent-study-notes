"""
================================================================================
会话存储模块 (tools/chat_store.py) — 详细注释版

【模块作用】
    在不引入数据库（MySQL/Redis/Mongo 等）的前提下，把多轮对话保存到本地 JSON
    文件里。每个会话对应一个文件：

        chat_history/<session_id>.json

    这样既满足"重启之后会话还在"的需求，又不增加运维负担。

【关键约定】
    1. 会话文件只在 add_message() 第一次写入时才落盘，
       保证磁盘上不会出现"没有任何提问"的空会话。
    2. session_id 必须通过 uuid.uuid4().hex[:12] 生成 —— 12 位十六进制足够
       防止碰撞，又方便用户在 URL 里看。
    3. 所有读/写入口都对 session_id 做 isalnum() 校验，
       防止用户传 ../../ 这种相对路径触发路径穿越。

【对外接口（app.py 会用到）】
    create_session(collection_name) -> dict   新建内存会话
    load_session(session_id)        -> dict|None
    list_sessions()                 -> list[dict]
    add_message(session, role, ...) -> dict
    delete_session(session_id)      -> bool
================================================================================
"""

import os       # 文件 / 目录相关操作
import json     # 会话以 JSON 格式落盘和读取
import uuid     # 生成全局唯一的会话 ID
from datetime import datetime   # 用于时间戳


# ---------- 目录常量 ----------

# 会话文件存放目录（项目根目录下的 chat_history/）
CHAT_DIR = 'chat_history'

# 启动时如果目录不存在就创建
if not os.path.exists(CHAT_DIR):
    os.makedirs(CHAT_DIR)


# ---------- 私有辅助函数 ----------

def _path(session_id):
    """
    根据 session_id 拼出对应的本地磁盘路径。
    加 .json 后缀，避免 session_id 取值可能撞上 OS 保留字（Windows 下 CON/NUL/AUX 等）。

    参数：
        session_id (str): 会话唯一标识（字母数字组成，12 位）

    返回：
        str: 形如 'chat_history/abcdef012345.json'
    """
    return os.path.join(CHAT_DIR, session_id + '.json')


def _save(session):
    """
    把内存里的 session 字典写入本地 JSON 文件。
    写入前先把 updated_at 更新到当前时间，调用方就不用自己管时间戳了。

    参数：
        session (dict): 必须包含 'id' 字段
    """
    # 每次落盘都更新一次 updated_at，用于列表展示时的「按时间倒序」
    session['updated_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    # ensure_ascii=False —— 保留中文不被转义；
    # indent=2 —— 美化输出，方便人肉查看文件内容。
    with open(_path(session['id']), 'w', encoding='utf-8') as f:
        json.dump(session, f, ensure_ascii=False, indent=2)


# ---------- 对外 API ----------

def create_session(collection_name):
    """
    在内存里新建一个会话字典。**不会**写到磁盘 —— 真正的落盘在第一次
    add_message() 时发生。这种"懒落盘"策略能保证磁盘里不会出现
    "没有任何提问"的空会话。

    参数：
        collection_name (str): 这个会话要绑定的知识库名称

    返回：
        dict: 形如
            {
                'id': 'abcdef012345',     # 12 位 hex
                'title': '新对话',
                'collection_name': '...',
                'created_at': '2026-09-28 16:30:00',
                'updated_at': '2026-09-28 16:30:00',
                'messages': []
            }
    """
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    # uuid.uuid4() 生成随机 UUID，.hex 转成 32 位 16 进制字符串，
    # [:12] 截前 12 位 —— 概率上 12 位 hex 已足够防碰撞
    return {
        'id': uuid.uuid4().hex[:12],
        'title': '新对话',
        'collection_name': collection_name,
        'created_at': now,
        'updated_at': now,
        'messages': [],   # 消息列表，每条是个 dict
    }


def load_session(session_id):
    """
    读出指定 ID 的会话字典（包含全部消息和元信息）。
    如果 session_id 非法（空串、含非字母数字）或文件不存在，返回 None。

    参数：
        session_id (str): 前端 / 其它模块传入的会话 ID

    返回：
        dict | None

    安全考虑：
        session_id.isalnum() 检查可以挡住所有非字母数字字符，
        包括 ../、带斜杠的路径、Windows 上的盘符等攻击向量。
    """
    # 防路径穿越：session_id 必须全是字母数字
    if not session_id or not session_id.isalnum():
        return None

    file_path = _path(session_id)
    if not os.path.exists(file_path):
        return None

    with open(file_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def list_sessions():
    """
    列出所有会话的摘要信息（不含完整的消息内容），按最后更新时间倒序。
    用于聊天页面右侧历史面板的渲染。

    返回：
        list[dict]: 每条摘要形如
            {
                'id': str,
                'title': str,
                'collection_name': str,
                'updated_at': str,
                'message_count': int
            }
    """
    sessions = []

    # 遍历 chat_history/ 里所有文件
    for name in os.listdir(CHAT_DIR):
        # 只处理 .json 后缀的文件
        if not name.endswith('.json'):
            continue

        # 去掉 .json 后缀还原 session_id
        session = load_session(name[:-5])
        if session:
            # 只取摘要字段，避免前端一次拿到上 MB 的全文
            sessions.append({
                'id': session['id'],
                'title': session['title'],
                'collection_name': session['collection_name'],
                'updated_at': session['updated_at'],
                'message_count': len(session['messages']),
            })

    # 按更新时间倒序：最近的会话排在最上面
    sessions.sort(key=lambda s: s['updated_at'], reverse=True)
    return sessions


def add_message(session, role, content, sources=None):
    """
    向指定的会话追加一条消息，并把更新后的会话写回磁盘。

    参数：
        session (dict): 当前会话对象（来自 create_session / load_session）
        role     (str): 'user'（用户提问）或 'assistant'（AI 回答）
        content  (str): 消息文本
        sources  (list|None): AI 回答附带的检索片段，仅 assistant 消息可能用到

    返回：
        dict: 更新后的会话（同一个对象，已经落盘）
    """
    # 拼出一条消息 dict，注意 time 只精确到分钟，节省空间也方便阅读
    message = {
        'role': role,
        'content': content,
        'time': datetime.now().strftime('%H:%M'),
    }
    if sources:
        # 只在 AI 回答时附带检索片段
        message['sources'] = sources

    # 把消息挂到会话的消息列表里
    session['messages'].append(message)

    # 第一次收到用户消息时，用问题前 20 个字作为会话标题，方便右侧列表识别
    if session['title'] == '新对话' and role == 'user':
        session['title'] = content[:20]

    # 落盘（_save 会顺手更新 updated_at）
    _save(session)
    return session


def delete_session(session_id):
    """
    删除某个会话对应的本地 JSON 文件。

    参数：
        session_id (str): 会话 ID

    返回：
        bool: 删除成功返回 True；ID 非法或文件不存在返回 False。

    安全考虑：
        isalnum() 校验防止通过 ../ 做路径穿越删除到项目外。
    """
    # 防路径穿越
    if not session_id or not session_id.isalnum():
        return False

    file_path = _path(session_id)
    if not os.path.exists(file_path):
        return False

    os.remove(file_path)
    return True
