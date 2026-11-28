from __future__ import annotations

import argparse
import json
import os
import sqlite3
from pathlib import Path

from dotenv import load_dotenv

from .agent import MemoryAgent


def main() -> None:
    """启动命令行演示程序。"""

    load_dotenv()
    parser = argparse.ArgumentParser(description="运行 LangChain 记忆 Agent")
    parser.add_argument("--user", default="alice", help="用户 ID，用于隔离长期记忆")
    parser.add_argument("--thread", default="demo", help="会话 ID，用于隔离短期记忆")
    parser.add_argument("--project", help="可选项目 ID，用于项目级长期记忆隔离")
    args = parser.parse_args()
    data_dir = Path(".memory_agent")
    data_dir.mkdir(exist_ok=True)
    from langgraph.checkpoint.sqlite import SqliteSaver

    checkpointer = SqliteSaver(sqlite3.connect(data_dir / "checkpoints.sqlite", check_same_thread=False))
    if not os.getenv("DASHSCOPE_API_KEY"):
        raise SystemExit("请设置 DASHSCOPE_API_KEY。")
    model = MemoryAgent._default_model()
    agent = MemoryAgent(model=model, checkpointer=checkpointer)
    thread_id = args.thread
    print(f"用户={args.user} 会话={thread_id}；输入 exit 退出")
    while True:
        try:
            text = input("你> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if text.lower() in {"exit", "quit"}:
            break
        if text == "/memories":
            result = agent.memory.get_all(filters={"user_id": args.user, "project_id": args.project, "thread_id": thread_id})
            items = result.get("results", result) if isinstance(result, dict) else result
            for item in items:
                print(f"- {item.get('id')}: {item.get('memory')}")
            continue
        if text == "/audit" and hasattr(agent.memory, "audit_log"):
            print(json.dumps(agent.memory.audit_log(args.user), ensure_ascii=False, indent=2))
            continue
        if text == "/export" and hasattr(agent.memory, "export_user"):
            print(json.dumps(agent.memory.export_user(args.user), ensure_ascii=False, indent=2))
            continue
        if text == "/maintain" and hasattr(agent.memory, "maintain"):
            print(json.dumps(agent.memory.maintain(args.user), ensure_ascii=False))
            continue
        if text == "/forget-all confirm" and hasattr(agent.memory, "purge_user"):
            agent.memory.purge_user(args.user)
            print("已彻底删除当前用户的长期记忆、证据与审计记录")
            continue
        if text.startswith("/forget "):
            memory_id = text.split(maxsplit=1)[1]
            result = agent.memory.get_all(filters={"user_id": args.user, "project_id": args.project, "thread_id": thread_id})
            items = result.get("results", result) if isinstance(result, dict) else result
            if not any(str(item.get("id")) == memory_id for item in items):
                print("未找到属于当前用户的记忆")
                continue
            agent.memory.delete(memory_id, user_id=args.user)
            print("已删除记忆")
            continue
        if text.startswith("/thread "):
            thread_id = text.split(maxsplit=1)[1]
            print(f"已切换会话：{thread_id}")
            continue
        result = agent.invoke(text, args.user, thread_id, args.project)
        print(f"Agent> {result['messages'][-1].content}")
        for event in result.get("trace", []):
            print(event)


if __name__ == "__main__":
    main()
