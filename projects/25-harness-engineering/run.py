from graph import build_graph
from utils import setup_logger

logger = setup_logger("Main")

def main():
    logger.info("🚀 Harness 最小可用版启动（含硬约束、反馈回路、上下文管理）")
    app = build_graph()
    initial_state = {
        "product": "WatchX Pro",
        "specs": "",
        "campaigns": {},
        "verification_results": [],
        "retry_count": 0,
        "test_retry_count": 0,
        "messages": [],
        "current_subtask": "plan",
        "handoff_doc": "",
        "session_id": "session_001",
        "test_feedback": "",
        "test_passed": False
    }
    final_state = app.invoke(initial_state)
    if final_state.get("test_passed"):
        logger.info("🎉 任务完成！最终文案已保存，测试通过。")
    else:
        logger.warning("⚠️ 任务完成，但测试未通过（已达重试上限），请检查生成的 JSON 文件。")

if __name__ == "__main__":
    main()