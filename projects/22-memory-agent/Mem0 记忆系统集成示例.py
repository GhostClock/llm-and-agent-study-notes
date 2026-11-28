# Mem0 记忆系统集成示例
# pip install mem0ai qdrant-client
#
# 说明：
# 1. LLM 与 Embedding 都使用 .env 中配置的阿里云百炼（DashScope）OpenAI 兼容接口；
# 2. 向量库使用 Qdrant 的本地磁盘模式（path=...），不需要单独启动 Qdrant 服务；
# 3. 示例使用独立目录 .memory_agent/mem0-demo，避免和正在运行的 Web 应用
#    （同样使用 Qdrant 本地模式）争抢同一把文件锁；
# 4. 图存储（Neo4j）默认关闭，避免依赖本地 Neo4j 服务，需要时取消注释即可。

import logging
import os
import sys
from pathlib import Path

# Windows 控制台默认 GBK，统一切到 UTF-8，避免中文输出乱码
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


def _rooted(value: str) -> Path:
    """把 .env 中的相对路径统一解析到项目根目录，避免受启动目录影响。"""
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


# 以下两项必须在 import mem0 之前设置：mem0 在导入时就会读取它们
os.environ.setdefault("MEM0_TELEMETRY", "false")
os.environ.setdefault("MEM0_DIR", str(_rooted(os.getenv("MEM0_DIR", ".memory_agent/mem0"))))
# 未安装 spaCy 时 mem0 会打印两条 warning，这里静音，不影响功能
logging.getLogger("mem0.utils.spacy_models").setLevel(logging.ERROR)

from mem0 import Memory  # noqa: E402

# 百炼兼容 OpenAI 的接口地址与密钥
API_KEY = os.getenv("DASHSCOPE_API_KEY")
BASE_URL = os.getenv("API_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen-max")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-v4")
EMBEDDING_DIMS = int(os.getenv("EMBEDDING_DIMENSIONS", "1024"))

if not API_KEY:
    raise RuntimeError("未找到 DASHSCOPE_API_KEY，请检查项目根目录下的 .env 文件")


# 记忆持久化目录：示例独占一份存储，不与 Web 应用共用
DEMO_DIR = _rooted(os.getenv("MEM0_DEMO_DIR", ".memory_agent/mem0-demo"))
MEM0_DIR = _rooted(os.getenv("MEM0_DIR", ".memory_agent/mem0"))
VECTOR_DIR = _rooted(os.getenv("MEM0_DEMO_VECTOR_DB", str(DEMO_DIR / "qdrant")))
HISTORY_DB = _rooted(os.getenv("MEM0_DEMO_HISTORY_DB", str(DEMO_DIR / "history.sqlite")))
MEM0_DIR.mkdir(parents=True, exist_ok=True)
VECTOR_DIR.mkdir(parents=True, exist_ok=True)
HISTORY_DB.parent.mkdir(parents=True, exist_ok=True)

# 初始化记忆客户端
config = {
    "llm": {
        "provider": "openai",
        "config": {
            "model": LLM_MODEL,
            "temperature": 0,
            "api_key": API_KEY,
            "openai_base_url": BASE_URL,
        },
    },
    "embedder": {
        "provider": "openai",
        "config": {
            "model": EMBEDDING_MODEL,
            "api_key": API_KEY,
            "openai_base_url": BASE_URL,
            "embedding_dims": EMBEDDING_DIMS,
        },
    },
    "vector_store": {
        "provider": "qdrant",
        "config": {
            "collection_name": "agent_memory",
            "path": str(VECTOR_DIR),          # 本地磁盘模式，无需 Qdrant 服务
            "embedding_model_dims": EMBEDDING_DIMS,
            "on_disk": True,
        },
    },

    "history_db_path": str(HISTORY_DB),
    # 记忆提取配置（v2 中通过 custom_instructions 传入提取要求）
    # 默认提取提示词没有指定语言，模型往往会输出英文；这里强制使用简体中文。
    "custom_instructions": (
        "【输出语言】所有记忆必须使用简体中文表述，严禁翻译成英文；"
        "专有名词、品牌名和编程语言名称保留原文。"
        "【提取要求】从对话中提取值得记住的事实、偏好和关系；"
        "每条记忆独立完整，合并相似记忆。"
    ),
}

try:
    memory = Memory.from_config(config)
except RuntimeError as exc:
    # Qdrant 本地模式同一时间只允许一个进程打开同一个目录。
    if "already accessed by another instance" in str(exc) or "already locked" in str(exc).lower():
        raise SystemExit(
            f"Qdrant 存储目录被其他进程占用：{VECTOR_DIR}\n"
            "请关闭正在运行的 Web 应用（python src/memory_agent/web.py）后再运行本示例，\n"
            "或删除 .memory_agent/mem0-demo 目录后重试。"
        ) from exc
    raise

USER_ID = "user_123"

# 示例默认每次运行前清空该用户的记忆，保证演示输出稳定；
# 设置 MEM0_DEMO_RESET=false 可保留历史记忆。
if os.getenv("MEM0_DEMO_RESET", "true").lower() in ("true", "1", "yes"):
    memory.delete_all(user_id=USER_ID)

# === 记忆写入：从对话中自动提取 ===
conversation = [
    {"role": "user", "content": "我下周要去上海出差，帮我订浦东的酒店"},
    {"role": "assistant", "content": "好的，我帮你搜索浦东的酒店。你偏好哪个价位？"},
    {"role": "user", "content": "500-800 一晚就行，最好离地铁站近"},
]

# Mem0 自动提取记忆
result = memory.add(
    messages=conversation,
    user_id=USER_ID,
    metadata={"session": "travel-planning"},
)
print("=== 记忆写入结果 ===")
for item in result.get("results", []):
    print(f"[{item.get('event', 'ADD')}] {item.get('memory')}")

# 提取的记忆：
# - "用户计划下周去上海出差"
# - "用户偏好浦东区域的酒店"
# - "用户预算 500-800 元/晚"
# - "用户偏好靠近地铁站的酒店"

# === 记忆检索：为下次对话提供上下文 ===
memories = memory.search(
    query="用户的酒店偏好",
    filters={"user_id": USER_ID},   # v2 使用 filters 传用户标识
    top_k=5,
)

print("\n=== 记忆检索结果 ===")
for mem in memories.get("results", []):
    category = (mem.get("metadata") or {}).get("category", "fact")
    print(f"[{category}] {mem.get('memory')}")

# 输出：
# [preference] 用户偏好靠近地铁站的酒店
# [preference] 用户预算 500-800 元/晚
# [plan] 用户计划去上海出差

# === 记忆更新：处理事实变更 ===
print("\n=== 记忆更新 ===")
# 先写入一条旧地址记忆，作为更新演示的对照
seed_result = memory.add(
    messages=[{"role": "user", "content": "我住在海淀区"}],
    user_id=USER_ID,
)
seed_results = seed_result.get("results", [])
# 注意：Mem0 2.x 的 add() 采用“增量提取”，不会自动覆盖冲突的旧事实；
# 需要拿到旧记忆的 id 后，显式调用 update()（或 delete()）。
if seed_results:
    old_memory = seed_results[0]
    print(f"[旧记忆] {old_memory.get('memory')}")
    memory.update(memory_id=old_memory["id"], text="用户住在北京市朝阳区")
    print("[UPDATE] 用户住在北京市朝阳区")
else:
    print("[WARN] 未写入旧地址记忆，跳过更新演示")

print("\n完成：记忆已保存到", VECTOR_DIR)

# 显式关闭 Qdrant 本地客户端和 SQLite 连接，避免解释器退出时 __del__ 打印 ImportError
try:
    client = getattr(getattr(memory, "vector_store", None), "client", None)
    if client is not None:
        client.close()
    memory.close()
except Exception:
    pass
