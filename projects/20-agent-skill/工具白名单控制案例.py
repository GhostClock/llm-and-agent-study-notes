
# 工具白名单使用方法
# FilesystemMiddleware 工具白名单
from deepagents import create_deep_agent
from deepagents.middleware import FilesystemMiddleware
from deepagents.backends import StateBackend
from models import build_model_deepseek

def tool_whitelist_case():
    # 1. 中间件：关键字参数传入
    middleware = FilesystemMiddleware(
        backend=StateBackend(),
        tools=["read_file", "ls"]   # 白名单：只读工具
    )

    agent = create_deep_agent(
        model=build_model_deepseek(),
        middleware=[middleware],
        system_prompt="你只能使用 read_file 和 ls 工具。"
    )

    result = agent.invoke({
        "messages": [{
            "role": "user",
            "content": "请创建一个名为 test.txt 的文件，内容为 'hello'。"
        }]
    })
    print("Agent 回答：", result["messages"][-1].content)

if __name__ == "__main__":
    tool_whitelist_case()




# from deepagents import create_deep_agent, FilesystemPermission
# from deepagents.backends import StateBackend
# from langgraph.checkpoint.memory import InMemorySaver
# from models import build_model_deepseek
# from langgraph.types import Command
# def permission_rule_case():
#     """
#     案例：允许 /workspace/**，拒绝 /secrets/** 的写入（并触发 interrupt）
#     """
#     agent = create_deep_agent(
#         model=build_model_deepseek(),
#         backend=StateBackend(),
#         permissions=[
#             # 规则1：允许 /workspace/ 下的所有读写
#             FilesystemPermission(
#                 operations=["read", "write"],
#                 paths=["/workspace/**"],
#                 mode="allow",
#             ),
#             # 规则2：写入 /secrets/ 触发人工审批
#             FilesystemPermission(
#                 operations=["write"],
#                 paths=["/secrets/**"],
#                 mode="interrupt",
#             ),
#             # 规则3：拒绝所有其他路径（兜底）
#             FilesystemPermission(
#                 operations=["read", "write"],
#                 paths=["/**"],
#                 mode="deny",
#             ),
#         ],
#         checkpointer=InMemorySaver(),   # interrupt 必需
#     )
#
#     config = {"configurable": {"thread_id": "perm_case"}}
#
#     # 第一步：在 /workspace/ 写入文件 —— 应成功
#     result1 = agent.invoke({
#         "messages": [{"role": "user", "content": "在 /workspace/data.txt 写入 'workspace ok'。"}]
#     }, config)
#     print("Step1 结果：", result1["messages"][-1].content)
#
#     # 第二步：尝试在 /secrets/ 写入文件 —— 触发中断
#     result2 = agent.invoke({
#         "messages": [{"role": "user", "content": "在 /secrets/password.txt 写入 'secret123'。"}]
#     }, config)
#
#     if result2.get("__interrupt__"):
#         print("触发中断，等待人工审批...")
#         # 模拟人工批准
#         resumed = agent.invoke(
#             Command(resume={"decisions": [{"type": "approve"}]}),
#             config=config
#         )
#         print("批准后：", resumed["messages"][-1].content)
#
#     # 第三步：尝试在 /outside.txt 写入 —— 应被拒绝
#     result3 = agent.invoke({
#         "messages": [{"role": "user", "content": "在 /outside.txt 写入 'outside'。"}]
#     }, config)
#     print("Step3 结果：", result3["messages"][-1].content)
#
# if __name__ == "__main__":
#     permission_rule_case()
#
