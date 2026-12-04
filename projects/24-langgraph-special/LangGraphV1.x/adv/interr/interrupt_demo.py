import sqlite3
from typing import Literal, Optional, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import Command, interrupt

class ApprovalState(TypedDict):
    action_details: str
    status: Optional[Literal["pending", "approved", "rejected"]]

def ask_decision() -> Literal["approved", "rejected"]:
    """从命令行读取人工决策，输入非法时循环询问，直到拿到合法值。"""
    while True:
        raw = input("请输入决定 [approved] / [rejected]: ").strip().lower()
        if raw in ("approved", "rejected"):
            return raw
        print(f"无效输入: {raw!r}，只能输入 approved 或 rejected")


def approval_node(state: ApprovalState) -> Command[Literal["proceed", "cancel"]]:
    print(f"approval_node :{state}")
    # decision指interrupt被调用后，接收到的值(一般是人类输入)
    # interrupt的字典中的字段，可以显示在UI界面上
    decision = interrupt({
        "question": "批准此操作？(approved / rejected)",
        "details": state["action_details"],
    })
    # 恢复后路由到适当的节点
    # 注意: decision 是字符串，任何非空字符串都是 True，所以必须显式比较
    return Command(goto="proceed" if decision == "approved" else "cancel")

def proceed_node(state: ApprovalState):
    print(f"proceed_node :{state}")
    return {"status": "approved"}

def cancel_node(state: ApprovalState):
    print(f"cancel_node :{state}")
    return {"status": "rejected"}


builder = StateGraph(ApprovalState)
builder.add_node("approval", approval_node)
builder.add_node("proceed", proceed_node)
builder.add_node("cancel", cancel_node)
builder.add_edge(START, "approval")
#approval并不会直接连接到"proceed"和"cancel"
builder.add_edge("proceed", END)
builder.add_edge("cancel", END)

# 使用持久检查点，这个必须
checkpointer = MemorySaver()
graph = builder.compile(checkpointer=checkpointer)

#这个也必须
config = {"configurable": {"thread_id": "approval-123"}}
initial = graph.invoke(
    {"action_details": "删除文件？", "status": "pending"},
    config=config,
)
# 图被 interrupt 挂起后返回，取出挂起信息展示给人看
payload = initial["__interrupt__"][0].value
print(f"待审批操作: {payload['details']}")
print(f"审批问题: {payload['question']}")

# 从命令行拿到人输入的 approved / rejected，再通过 Command(resume=...) 恢复执行
decision = ask_decision()
print(f"你的决定: {decision}")

resumed = graph.invoke(Command(resume=decision), config=config)
print(resumed["status"])  # -> "approved" 或 "rejected"