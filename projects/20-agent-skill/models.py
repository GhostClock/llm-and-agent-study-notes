
import os
from pathlib import Path

from deepagents.backends.utils import create_file_data
from langchain_openai import ChatOpenAI


ROOT = Path(__file__).resolve().parent
RUNTIME_ROOT = ROOT / "runtime_data"
def build_model_deepseek():
    """创建 DeepSeek 的 OpenAI 兼容客户端。"""
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        raise RuntimeError("请先设置环境变量 DEEPSEEK_API_KEY")

    return ChatOpenAI(
        model="deepseek-v4-flash",
        api_key=api_key,
        base_url="https://api.deepseek.com/v1",
        timeout=120,  # 推理模型建议较长超时
        max_retries=1,
    )

def build_model():
    """创建 qwen 的 OpenAI 兼容客户端。"""
    api_key = os.getenv("DASHSCOPE_API_KEY")
    if not api_key:
        raise RuntimeError("请先设置环境变量 DASHSCOPE_API_KEY")

    return ChatOpenAI(
        model="qwen3.7-flash",
        api_key=api_key,
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        timeout=60,
        max_retries=1,
    )


def workspace_path(name):
    """创建并返回某个案例的独立工作目录。"""
    path = RUNTIME_ROOT / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def skill_markdown(name, description, instructions):
    """构造符合 Agent Skills 规范的 SKILL.md。"""
    return (
        "---\n"
        f"name: {name}\n"
        f"description: {description}\n"
        "license: MIT\n"
        "compatibility: 需要 Deep Agents 内置文件系统工具\n"
        "metadata:\n"
        "  author: langchain-learning\n"
        "  version: '1.0'\n"
        "allowed-tools: read_file write_file edit_file\n"
        "---\n\n"
        f"# {name}\n\n{instructions.strip()}\n"
    )


def write_skill(
    source_root,
    *,
    name,
    description,
    instructions,
    supporting_files=None,
):
    """在指定 Skill source 下创建一个完整 Skill。"""
    skill_root = source_root / name
    skill_root.mkdir(parents=True, exist_ok=True)
    (skill_root / "SKILL.md").write_text(
        skill_markdown(name, description, instructions),
        encoding="utf-8",
    )
    for relative_path, content in (supporting_files or {}).items():
        target = skill_root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return skill_root


def prepare_release_skill(source_root):
    """创建一个带 references、assets 和 scripts 的发布说明 Skill。"""
    return write_skill(
        source_root,
        name="release-writer",
        description=(
            "根据变更列表编写简洁的中文软件发布说明。用户要求发布说明、变更日志或版本摘要时使用."
        ),
        instructions="""
            ## Instructions

            1. 写作前读取 `references/style-guide.md` 。
            2. 使用 `assets/release-template.md`中的结构。
            3. 将用户可见的变更放在实现细节之前。
            4. 以指定标记结尾。

            仅在选择此 Skill 时加载参考资料和模板。
            """,
        supporting_files={
            "references/style-guide.md": (
                "# Style Guide\n\n"
                "- 使用简短的中文句子.\n"
                "- 将条目分为新增、变更和修复.\n"
                "- 不要虚构变更.\n"
            ),
            "assets/release-template.md": (
                "# Version <number>\n\n"
                "## Added\n\n## Changed\n\n## Fixed\n"
            ),
            "scripts/normalize.py": (
                "import sys\n\n"
                "text = ' '.join(sys.argv[1:]).strip()\n"
                "print(' '.join(text.split()).upper())\n"
            ),
        },
    )


def skill_files_for_state(source_path="/skills"):
    """创建可注入 StateBackend files 字段的 Skill 数据。"""
    content = skill_markdown(
        "state-helper",
        "解释 StateBackend 的持久化机制。用于回答线程本地文件相关问题.",
        "用中文回答，最后以 STATE-SKILL-ACTIVE 结束.",
    )
    return {
        f"{source_path}/state-helper/SKILL.md": create_file_data(content),
    }


def invoke_and_print(agent, query, *, files=None, config=None, context=None):
    """调用 Agent 并打印最终回答。"""
    input_data = {
        "messages": [{"role": "user", "content": query}],
    }
    if files is not None:
        input_data["files"] = files

    invoke_kwargs = {}
    if config is not None:
        invoke_kwargs["config"] = config
    if context is not None:
        invoke_kwargs["context"] = context

    result = agent.invoke(input_data, **invoke_kwargs)
    print("最终回答:", result["messages"][-1].content)
    return result
