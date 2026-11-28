"""
================================================================================
会话存储模块 (chat_store.py)

【作用】用本地 JSON 文件保存多轮会话记录（不依赖数据库）。
每个会话一个文件，存放在项目根目录的 chat_history/ 文件夹下：
    chat_history/<session_id>.json

================================================================================
"""

import os
import json
import uuid
from datetime import datetime

# 会话文件存放目录
CHAT_DIR = 'chat_history'

# 目录不存在则创建
if not os.path.exists(CHAT_DIR):
    os.makedirs(CHAT_DIR)


def _path(session_id):
    """根据会话ID得到对应的文件路径"""
    return os.path.join(CHAT_DIR, session_id + '.json')


def _save(session):
    """把会话写入本地 JSON 文件"""
    session['updated_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    with open(_path(session['id']), 'w', encoding='utf-8') as f:
        json.dump(session, f, ensure_ascii=False, indent=2)


def create_session(collection_name):
    """
    新建一个会话 —— 只在内存中构建 dict，不写磁盘。
    会话文件在 add_message 写入第一条消息时才首次保存，
    保证磁盘上不会出现"没有任何提问"的空会话。
    """
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    return {
        'id': uuid.uuid4().hex[:12],
        'title': '新对话',
        'collection_name': collection_name,
        'created_at': now,
        'updated_at': now,
        'messages': [],
    }


def load_session(session_id):
    """
    读取一个会话。
    校验 session_id 只含字母数字，防止路径穿越（如 ../../）。
    会话不存在返回 None。
    """
    if not session_id or not session_id.isalnum():
        return None

    file_path = _path(session_id)
    if not os.path.exists(file_path):
        return None

    with open(file_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def list_sessions():
    """列出所有会话摘要，按最后更新时间倒序（最新的在最上面）"""
    sessions = []
    for name in os.listdir(CHAT_DIR):
        if not name.endswith('.json'):
            continue
        session = load_session(name[:-5])
        if session:
            sessions.append({
                'id': session['id'],
                'title': session['title'],
                'collection_name': session['collection_name'],
                'updated_at': session['updated_at'],
                'message_count': len(session['messages']),
            })
    sessions.sort(key=lambda s: s['updated_at'], reverse=True)
    return sessions


def add_message(session, role, content, sources=None):
    """
    向会话追加一条消息并保存到本地文件。

    参数 session 是 create_session / load_session 返回的会话 dict
    （新会话在第一次调用本函数时才真正落盘）。

    role: 'user'（用户提问）或 'assistant'（AI 回答）
    sources: AI 回答附带的检索片段（仅 assistant 消息有）
    返回更新后的会话。
    """
    message = {
        'role': role,
        'content': content,
        'time': datetime.now().strftime('%H:%M'),
    }
    if sources:
        message['sources'] = sources

    session['messages'].append(message)

    # 用第一条用户提问的前 20 个字作为会话标题
    if session['title'] == '新对话' and role == 'user':
        session['title'] = content[:20]

    _save(session)
    return session


def delete_session(session_id):
    """
    删除一个会话的本地记录文件。
    校验 session_id 只含字母数字，防止路径穿越。
    删除成功返回 True；会话不存在或 ID 非法返回 False。
    """
    if not session_id or not session_id.isalnum():
        return False

    file_path = _path(session_id)
    if not os.path.exists(file_path):
        return False

    os.remove(file_path)
    return True
