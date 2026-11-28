from datetime import datetime
import os
import json
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import JsonOutputParser

from models import get_ali_model_client

# 1. 业务定义池（所有 AI 具备的能力）、是由人完成，更多的是由产品经理来定义。
CAPABILITIES = {
    "订机票": ["起点", "终点", "时间", "座位等级（经济舱/商务舱）", "座位偏好（靠窗/靠过道/无要求）"],
    "订酒店": ["城市", "入住日期", "离店日期", "房型（单间、大床房、双人房）", "人数"],
    "打车": ["出发地", "目的地", "车型"],
    "订餐厅": ["城市", "餐厅名", "人数", "时间"]
}

# 指定大模型
llm = get_ali_model_client()

# --- 第一步：动态规划器 (Planner) ---
planner_prompt = ChatPromptTemplate.from_template("""
你是一个行程规划专家。请分析用户的输入，从可选业务列表中识别出用户想要办理的所有业务。
可选业务：{available_tasks}

用户输入："{user_input}"

请仅返回一个 JSON 数组，包含识别到的业务名称。
示例：["订机票", "订酒店"]
""")

planner_chain = planner_prompt | llm | JsonOutputParser()

# 定义执行器提示词
executor_prompt = ChatPromptTemplate.from_template("""
你现在是【{focus_task}】业务的专职处理插件。

### 上下文背景：
- 当前系统日期：{sys_date}
- 原始总需求："{global_context}"
- **已完成任务的数据(供参考联动)**：{global_memory}

### 任务：
1. 提取字段：{allowed_slots}。
2. **逻辑联动**：如果用户说“当天”、“同上”、“那里”，请从“已完成任务的数据”或“原始总需求”中寻找对应关联（如机票终点即酒店城市，机票时间即酒店入住时间）。
3. **确认机制**：如果信息已全，列出清单并问用户“是否准确？(1确认/0修改)”。
4. **结束判定**：如果用户回复“1”、“确认”、“准确”，必须将 is_done 设为 true。

### 格式:
1. 在用户补全的时候，以数字列表的方式列出待补全的数据项。

### 当前状态：
- 当前槽位数据：{current_slots}
- 用户最新输入：{user_input}
- 是否已询问过确认：{has_confirmed_asked}

返回规范 JSON：
{{
    "updated_slots": {{...}},
    "ai_response": "追问或确认话术",
    "is_done": true/false,
    "has_confirmed_asked": true/false
}}
""")

def run_dynamic_agent(raw_input):
    print(f"\033[1;35m[原始输入]\033[0m: {raw_input}")

    # 第一步：动态规划
    task_queue = planner_chain.invoke({
        "available_tasks": str(list(CAPABILITIES.keys())),
        "user_input": raw_input
    })
    print(f"\033[1;34m[规划完成] 识别到任务清单：{task_queue}\033[0m")

    # 第二步：隔离执行任务
    final_results = {}

    sys_date = datetime.now().strftime("%Y-%m-%d")

    for task in task_queue:
        if task not in CAPABILITIES: continue

        print(f"\n\033[1;44m >>> 正在处理子任务：{task} <<< \033[0m")

        # 核心：初始化只包含本业务的，切断与其他业务的联系
        allowed_slots = CAPABILITIES[task]
        current_slots = {k: None for k in allowed_slots}
        has_confirmed_asked = False
        current_user_msg = ""  # 第一轮靠 global_context 驱动

        while True:
            executor_chain = executor_prompt | llm | JsonOutputParser()
            res = executor_chain.invoke({
                "focus_task": task,
                "sys_date": sys_date,
                "global_context": raw_input,
                "global_memory": json.dumps(final_results, ensure_ascii=False),
                "allowed_slots": ", ".join(allowed_slots),
                "current_slots": json.dumps(current_slots, ensure_ascii=False),
                "user_input": current_user_msg,
                "has_confirmed_asked": has_confirmed_asked
            })

            current_slots = res["updated_slots"]
            has_confirmed_asked = res["has_confirmed_asked"]

            # 策略：AI 判定完成 或 代码硬拦截确认信号
            if res["is_done"] or (current_user_msg.strip() == "1" and has_confirmed_asked):
                print(f"\033[1;32m[✓] {task} 任务已最终确认。\033[0m")
                final_results[task] = current_slots
                break

            # 打印 AI 回复
            print(f"\n\033[1;33mAI ({task})：\033[0m\n{res['ai_response']}")

            # 获取用户输入
            current_user_msg = input("您的回答 (输入 quit 退出): ")
            if current_user_msg.lower() in ['exit', 'quit']: return

            # 如果用户在确认阶段输入 0，重置询问状态
            if current_user_msg.strip() == "0":
                has_confirmed_asked = False

    print("\n" + "=" * 30)
    print("\033[1;32m[全量任务交付报告]\033[0m")
    print(json.dumps(final_results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    # 测试1
    user_input1 = "帮我订长沙去北京的机票"

    # 测试2
    user_input2 = "帮我订长沙去北京的机票，还要北京的酒店"

    # 测试3
    user_input3 = "帮我订长沙去北京的机票，还要北京的酒店，到了北京帮我叫个专车去酒店"

    run_dynamic_agent(user_input2)