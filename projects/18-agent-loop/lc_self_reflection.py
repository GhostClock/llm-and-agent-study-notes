from langchain_openai import ChatOpenAI
from langchain_core.prompts import PromptTemplate
from dotenv import load_dotenv
from models import get_lc_o_model_client
load_dotenv()

# 1. 初始化模型
model = get_lc_o_model_client()
"""
执行
反思（评价）--- 评估
修正
取舍   机制 会额外调用token： 简单的闲聊的场景 无需开启； 高准确率需求 -- 设置1-3轮的自省
"""

# ======================
# 模式1：Thinking（深度思考/推理）
# ======================
def thinking_agent(task: str) -> str:
    """先深度思考：怎么做、步骤、逻辑、风险"""
    prompt = PromptTemplate.from_template("""
任务：{task}
请深度思考：
1. 任务目标是什么
2. 正确步骤是什么
3. 可能出错的地方
4. 最终应该输出什么
思考过程：
1. 输出深度思考过程
2. 输出初步回答结果
""")
    chain = prompt | model   #  | 管道的方式把提示词的结果给大模型
    result = chain.invoke({"task": task})
    return result.content


# ======================
# 模式2：Self-Reflection（自我反思/检查）
# ======================
def reflection_agent(task: str, answer: str) -> str:
    """反思：检查答案是否正确、完整、合理、有没有错误"""
    prompt = PromptTemplate.from_template("""
任务：{task}
回答：{answer}
请严格反思检查：
1. 回答是否正确
2. 有没有遗漏
3. 有没有错误
4. 如何修正优化
反思结果：
1.输出深度思考过程
2.输出初步结果
""")
    chain = prompt | model
    result = chain.invoke({"task": task, "answer": answer})
    return result.content


# ======================
# 模式3：Thinking + Self-Reflection 完整闭环
# ======================
def thinking_reflection_agent(task: str):
    print("=" * 50)
    print("任务：", task)
    print("=" * 50)

    # 1. 思考
    print("\n【Thinking 深度思考】")
    think_result = thinking_agent(task)
    print(think_result)

    # 2. 生成初步答案
    print("\n 【生成初步答案】")
    answer_prompt = PromptTemplate.from_template(f"根据思考结果{think_result}，完成任务：{task}")
    print('生成初步答案的模板',answer_prompt)
    # (answer_prompt | model) ---
    chain = answer_prompt | model
    answer = chain.invoke({"task": task, "think_result": think_result}).content
    print(answer)

    # 3. 自我反思
    print("\n【Self-Reflection 自我反思】")
    reflect_result = reflection_agent(task, answer)
    print(reflect_result)

    # 4. 修正 → 最终答案
    print("\n 【反思修正 → 最终答案】")
    final_prompt = PromptTemplate.from_template("""
任务：{task}
原答案：{answer}
反思建议：{reflect}
请给出修正后的最终答案：
""")
    final_answer = (final_prompt | model).invoke({
        "task": task,
        "answer": answer,
        "reflect": reflect_result
    }).content
    print(final_answer)

    return final_answer

# 运行测试

if __name__ == "__main__":
    # 你可以换成任何任务：数学题、文案、代码、方案、推理题
    # task = "15乘8加20等于多少？请写出计算过程"
    task = "写一段50字以内的人工智能介绍"
    # task = "检查这段代码有没有错误：print(15*8+20)"
    thinking_reflection_agent(task)