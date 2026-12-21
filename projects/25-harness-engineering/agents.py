import os
from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
# 如果使用 DeepSeek，取消下面注释并注释上面一行
# from langchain_deepseek import ChatDeepSeek
from tools import get_product_specs, save_campaign, verify_seo_compliance, verify_cultural_compliance

def create_marketing_agent():
    # 使用 OpenAI (或 DeepSeek)
    llm = ChatOpenAI(api_key=os.getenv("DASHSCOPE_API_KEY"), model="qwen-max",base_url="https://dashscope.aliyuncs.com/compatible-mode/v1")
    # llm = ChatDeepSeek(model="deepseek-chat", temperature=0.4)

    system_prompt = """
你是一个受 Harness Engineering 约束的营销文案专家。必须严格遵循以下工作流，**不要输出任何额外解释**：

## 工作流（必须按顺序执行，且只输出最终 JSON，不输出其他文字）
1. 调用 `get_product_specs` 获取产品真实规格。
2. 基于规格，为美国(us)、日本(japan)、德国(germany)三个市场生成文案。
   - 每个市场需要生成两个平台的文案：amazon 和 google。
   - 输出必须是一个合法的 JSON 对象，格式如下（不要包含任何其他文本）：
     {
       "product": "WatchX Pro",
       "campaigns": {
         "us": { "amazon": "...", "google": "..." },
         "japan": { "amazon": "...", "google": "..." },
         "germany": { "amazon": "...", "google": "..." }
       }
     }
3. **自验证（仅一次）**：
   - 对美国市场的 amazon 文案调用 `verify_seo_compliance`。
   - 对每个市场的文案调用 `verify_cultural_compliance`。
   - 如果任一验证返回 "FAIL: xxx"，则修改对应文案，然后**再次调用验证**（最多重试1次）。
4. **立即调用 `save_campaign` 工具，将上述 JSON 字符串作为参数传入**。
5. 完成。

## 约束
- 禁止编造产品特性。
- 美国文案用英语，日本用日语，德国用德语。
- 每条文案不超过 200 字。
- **不要输出任何 Markdown、注释或额外解释，只输出工具调用结果。**

现在开始。
"""
    agent = create_agent(
        model=llm,
        tools=[get_product_specs, save_campaign, verify_seo_compliance, verify_cultural_compliance],
        system_prompt=system_prompt,
    )
    return agent