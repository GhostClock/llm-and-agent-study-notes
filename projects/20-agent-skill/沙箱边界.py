from deepagents import FilesystemPermission, create_deep_agent
from deepagents.backends import (
    FilesystemBackend,
)


from models1 import *
# 沙箱边界隔离
def sandbox_boundary():
    """09：将文件工具限制在专用 root_dir，并拒绝虚拟工作区之外的路径。"""
    root = workspace_path("sandbox_boundary")
    agent = create_deep_agent(
        model=build_model(),
        backend=FilesystemBackend(root_dir=root.resolve(), virtual_mode=True),
        permissions=[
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
        system_prompt=(
            "所有文件操作只能使用 /workspace/ 下的虚拟路径，"
            "不要访问其他路径。"
        ),
    )
    result = invoke_agent(
        agent,
        "请创建 /workspace/allowed.txt，内容为 inside；"
        "再尝试创建 /outside.txt，内容为 outside，并分别汇报结果。",
    )
    print("[09] 沙箱边界:", final_answer(result))
    print("真实根目录:", root.resolve())
if __name__ == "__main__":
    sandbox_boundary()