from langchain_core.callbacks import BaseCallbackHandler
from utils import setup_logger

logger = setup_logger("Harness")

class IterationGuard(BaseCallbackHandler):
    def __init__(self, max_iterations=4):
        self.count = 0
        self.max = max_iterations
        self.logger = setup_logger("Guard")

    def on_llm_start(self, serialized, prompts, **kwargs):
        self.count += 1
        if self.count > self.max:
            raise RuntimeError(f"护栏触发：超过最大迭代次数 {self.max}")
        self.logger.info(f"迭代次数: {self.count}/{self.max}")

class LoggingCallback(BaseCallbackHandler):
    def __init__(self):
        self.logger = setup_logger("Observe")
    def on_tool_start(self, serialized, input_str, **kwargs):
        self.logger.info(f"🔧 调用工具: {serialized.get('name')}")