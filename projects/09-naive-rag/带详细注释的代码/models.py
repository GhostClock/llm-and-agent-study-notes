"""
================================================================================
数据模型模块 (tools/models.py) — 详细注释版

【模块作用】
    当前实现里，这是一个最小占位模块 —— 主要为了：
        1. 留出"以后放 Pydantic / dataclass 数据模型"的位置；
        2. 让 rag.py 里的 `from tools.models import *` 不会报错。

    目前导入了 pydantic 库，但没有显式使用；
    pydantic.BaseModel 会在未来用于：
        - 入参 schema 校验（API 层）；
        - 内部数据结构的形式化定义；
        - JSON 序列化 / 反序列化（pydantic v2 直接 dump_json 即可）。

【环境变量】
    本模块顶部做了一件事：把 dashscope embedding 相关的环境变量从
    .env 文件加载到 os.environ 里。这样 chroma.py 等模块再去
    `os.getenv("DASHSCOPE_API_KEY")` 时才能拿到 key。

    注意：加载顺序很重要 —— 必须在第一次访问 os.getenv 之前执行，
    因此这里放在模块顶层语句里（import 时立即生效）。
================================================================================
"""

# 标准库
import os       # 用于读取环境变量

# 第三方库
from dotenv import load_dotenv    # 把 .env 文件里的内容加载到环境变量
import pydantic                  # Pydantic 数据建模库（占位导入）


# -----------------------------------------------------------------------------
# 启动时立刻把 .env 文件里的环境变量注入到进程环境里。
# 这是这一行最关键的作用：保证任何后续 `os.getenv("DASHSCOPE_API_KEY")`
# 都能读到 API Key 而不是 None。
# -----------------------------------------------------------------------------
load_dotenv()


# -----------------------------------------------------------------------------
# pydantic 数据模型占位区
# -----------------------------------------------------------------------------
# 当前没有任何 Pydantic 模型，仅保留这个空类表示「这里将来是放模型的」。
# 一旦业务变复杂，可以按下面这种方式加：
#
#   from pydantic import BaseModel
#   class ChatRequest(BaseModel):
#       message: str
#       session_id: str | None = None
#
#   class ChatMessage(BaseModel):
#       role: str          # 'user' 或 'assistant'
#       content: str
#       time: str
#       sources: list[str] | None = None
# -----------------------------------------------------------------------------
class _Placeholder:
    """占位模型：等以后出现结构化数据需求时删掉它替换成真正的 Pydantic 模型。"""
    pass
