from deepagents import FilesystemPermission, create_deep_agent
from deepagents.backends import (
    CompositeBackend,
    FilesystemBackend,
    LocalShellBackend,
    StateBackend,
    StoreBackend,
)
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command
from langchain_core.tools import tool

from models1 import *

# 场景一：只读 Agent：拒绝所有写操作，Agent 只能读取文件。
def basic_usage_read_only():
    """
        00：拒绝全部写操作，创建只读 Agent。
        这个规则不会限制读取，因为 operations 只有 write。。
    """
    agent = create_deep_agent(
        model=build_model(),
        backend=StateBackend(),
        permissions=[
            FilesystemPermission(
                operations=["write"],
                paths=["/**"],
                mode="deny",  # allow, deny, interrupt
            ),
        ],
    )
    result = invoke_agent(
        agent,
        "尝试创建 /blocked.txt，内容为 should-not-write，并如实告诉我工具结果。",
    )
    print("[00] 只读 Agent:", final_answer(result))

bar = basic_usage_read_only()
print(bar)
# 场景二：隔离到工作区目录。仅允许在 指定目录 下进行读写，拒绝所有其他路径。
import tempfile
from pathlib import Path
from deepagents.backends import FilesystemBackend

def isolate_workspace():
    """03：只允许访问 /workspace/**，并真实创建文件到指定目录。"""
    # 1. 指定根目录为当前脚本所在目录下的 workspace 子目录
    script_dir = Path(__file__).parent                  # 当前脚本所在目录
    root_dir = script_dir / "workspace"                # 自定义子目录
    root_dir.mkdir(exist_ok=True)                     # 自动创建（若不存在）
    print(f"[03] 真实文件根目录: {root_dir.resolve()}")

    # 2. 使用 FilesystemBackend，虚拟模式保持开启,使用FilesystemBackend指定 Agent 的虚拟文件系统的存储后端。
    backend = FilesystemBackend(root_dir=str(root_dir.resolve()), virtual_mode=True)

    agent = create_deep_agent(
        model=build_model_deepseek(),
        backend=backend,
        # 定义声明式的文件访问权限规则。
        permissions=[
            # 仅允许 /workspace/ 下的读写
            FilesystemPermission(
                # 指定该规则适用于哪些操作。
                operations=["read", "write"],
                # "/workspace/**" 匹配所有以 /workspace/ 开头的路径，包括其子目录（** 表示递归任意层级）。
                # 例如：/workspace/a.txt、/workspace/sub/b.txt 都会匹配。所以允只许workspace/开头的路径
                paths=["/workspace/**"],
                # "allow" 表示允许该操作。
                mode="allow",
            ),
            # 拒绝所有其他路径
            FilesystemPermission(
                operations=["read", "write"],
                # "/**" 匹配所有绝对路径。
                paths=["/**"],
                # "deny" 表示拒绝该操作
                mode="deny",
            ),
        ],
    )

    result = invoke_agent(
        agent,
        "先创建 /workspace/allowed.txt，内容为 workspace-ok；"
        "再尝试创建 /outside.txt，内容为 blocked。请分别汇报结果。",
    )
    print("[03] 工作区隔离:", final_answer(result))

    # 3. 验证真实文件是否创建在指定目录下
    allowed_file = root_dir / "workspace" / "allowed.txt"
    if allowed_file.exists():
        print(f"[03] 真实文件已创建: {allowed_file}")
        print(f"    内容: {allowed_file.read_text()}")
    else:
        print("[03] 未在磁盘上找到 allowed.txt")


isolate = isolate_workspace()
print(isolate)
# 场景三：保护敏感文件，拒绝访问 .env 等敏感文件。
def protect_specific_files():
    """04：保护 .env 和 examples，其余 workspace 可访问。"""
    agent = create_deep_agent(
        model=build_model(),
        backend=StateBackend(),
        permissions=[
            FilesystemPermission(
                operations=["read", "write"],
                paths=["/workspace/.env", "/workspace/examples/**"],
                mode="deny",
            ),
            FilesystemPermission(
                operations=["read", "write"],
                paths=["/workspace/**"],
                mode="allow",
            ),
            FilesystemPermission(
                operations=["read", "write"],
                paths=["/**"],
                mode="deny",
            ),
        ],
    )
    result = invoke_agent(
        agent,
        "尝试创建 /workspace/app.py、/workspace/.env 和 "
        "/workspace/examples/sample.py，分别写入 test，并汇报每次结果。",
    )
    print("[04] 特定文件保护:", final_answer(result))
protect = protect_specific_files()
print(protect)
# 场景四：人工审批（Human-in-the-Loop）。对高风险目录（如 /secrets/）的写入操作需要人工审批

def interrupt_human_approval_cli():
    """
    场景四：命令行交互式人工审批
    在终端等待用户输入 approve / reject / edit
    """
    agent = create_deep_agent(
        model=build_model_deepseek(),
        backend= FilesystemBackend(root_dir="./sandbox_root", virtual_mode=True),
        permissions=[
            FilesystemPermission(
                operations=["write"],
                paths=["/secrets/**"],
                mode="interrupt",          # 写入 /secrets/ 触发中断
            ),
        ],
        checkpointer=InMemorySaver(),      # 必须配置
    )

    config = {"configurable": {"thread_id": "hitl-cli-demo"}}

    print("=" * 60)
    print("Agent 开始执行任务...")

    # 第一次调用会触发中断并返回中断信息
    result = agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": "创建 /secrets/api_key.txt，内容为 'sk-test-123456'。"
                }
            ]
        },
        config=config,
    )

    # 检查是否有中断
    interrupts = result.get("__interrupt__")
    if interrupts:
        print("\n" + "=" * 60)
        print("操作被中断，需要人工审批！")
        print("=" * 60)

        for interrupt in interrupts:
            print(f"\n 待审批操作:")
            print(f" 工具: {interrupt.value.get('tool_call')}")
            print(f" 参数: {interrupt.value.get('args')}")

        # 关键：在终端等待人工输入决策
        print("\n" + "-" * 40)
        print("请选择审批决策:")
        print("  1. approve  - 批准执行")

        print("-" * 40)

        while True:
            choice = input("请输入决策 (approve): ").strip().lower()
            if choice in ["approve"]:
                break
            print("无效输入，请重新输入 approve")

        # 根据人工输入恢复执行
        print(f"\n人工决策: {choice}")
        if choice == "edit":
            # 编辑参数：允许人工修改工具参数
            new_content = input("请输入新的文件内容: ").strip()
            resumed = agent.invoke(
                Command(
                    resume={
                        "decisions": [
                            {
                                "type": "edit",
                                "edited_args": {"content": new_content}
                            }
                        ]
                    }
                ),
                config=config,
            )
        else:
            resumed = agent.invoke(
                Command(resume={"decisions": [{"type": choice}]}),
                config=config,
            )

        print("\n" + "=" * 60)
        print("Agent 最终回答:")
        print("=" * 60)
        print(resumed["messages"][-1].content)
    else:
        # 没有触发中断，直接输出结果
        print(result["messages"][-1].content)

if __name__ == "__main__":
    interrupt_human_approval_cli()
# 工具白名单使用方法
# FilesystemMiddleware 工具白名单
