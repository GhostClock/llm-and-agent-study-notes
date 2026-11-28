from langchain_core.tools import tool
from models import get_lc_o_model_client
import json
import re
"""
需求：贷款申请自动审批
自动完成数据校验 → 算批准额度 → 提交申请三步，并给出自然语言回复。
"""
# ============================================================
# 1. 定义三个工具
#    - @tool 装饰器让函数变成 LangChain 工具对象，
#      通过 .invoke({...}) 调用，方便后续统一调度
#    - 参数用 dict 传入（键名必须与函数形参一致）
# ============================================================

@tool
def validate_form(age: int, monthly_income: float, loan_amount: float) -> str:
    """验证表单，返回 VALID 或错误信息。"""
    # 逐条校验，第一条不满足就返回（快速失败）
    if age < 18:
        return "INVALID: 年龄必须≥18"
    if monthly_income <= 0:
        return "INVALID: 月收入必须>0"
    if loan_amount <= 0:
        return "INVALID: 贷款金额必须>0"
    # 风控规则：贷款总额不得超过月收入的 36 倍（相当于 3 年收入）
    if loan_amount > monthly_income * 36:
        return "INVALID: 贷款金额不能超过月收入的36倍"
    return "VALID"


@tool
def calculate_max_loan(age: int, monthly_income: float, loan_amount: float) -> str:
    """计算最大可贷额度，返回数字字符串。"""
    # 额度公式：月收入 × 12 × 0.5（即年收入的一半）
    # 返回 str 是为了后续步骤能统一当占位符文本替换
    return str(monthly_income * 12 * 0.5)


@tool
def submit_form(age: int, monthly_income: float, loan_amount: float, max_loan: str) -> str:
    """提交最终申请。"""
    # max_loan 由上一步计算得出（占位符替换后是字符串），这里转 float 用于格式化
    return f"申请已提交！年龄 {age}，月收入 {monthly_income}，申请额度 {loan_amount}，批准额度 {float(max_loan):.2f}"


# 工具名 → 工具对象 的映射表，主流程里通过名字查找
TOOLS = {t.name: t for t in (validate_form, calculate_max_loan, submit_form)}
# ============================================================
# 2. 占位符替换
#    目的：把计划里写的 "{{step_2_result}}" 替换成第 2 步的真实执行结果
# ============================================================

def fill(params, results):
    # dict：递归处理每个 value（参数对象一般就是这一层）
    if isinstance(params, dict):
        return {k: fill(v, results) for k, v in params.items()}
    # list：递归处理每个元素
    if isinstance(params, list):
        return [fill(x, results) for x in params]
    # str：判断整个字符串是否就是一个占位符
    if isinstance(params, str):
        # 用 fullmatch 而非 search，要求“整段就是占位符”，避免误替换
        # {+ / }+ 兼容 {xxx} 和 {{xxx}} 两种写法
        m = re.fullmatch(r"\{+(\w+)\}+", params)
        if m and m.group(1) in results:  # 结果里确实有这一步
            return results[m.group(1)]  # 直接用真实值替换（可能是数字或字符串）
    # 其他类型（int/float/list 等）原样返回
    return params


# ============================================================
# 3. 主流程：Plan（让模型拆步骤）→ Execute（按顺序跑工具）→ Summarize
# ============================================================

def plan_and_execute(user_input: str):
    model = get_lc_o_model_client()

    # ---------- 阶段 1：规划 ----------
    # 用 Few-shot 示例让模型输出固定结构的 JSON：
    #   [{"step": 序号, "tool": 工具名, "params": {...}}, ...]
    # 注意 prompt 里的 {{ }} 是因为外层是 f-string，两个大括号才转义成一个
    plan_prompt = f"""把用户需求拆成 JSON 步骤数组。用户需求：{user_input}

        工具：
        - validate_form(age, monthly_income, loan_amount) → "VALID" 或错误
        - calculate_max_loan(age, monthly_income, loan_amount) → 数字字符串
        - submit_form(age, monthly_income, loan_amount, max_loan) — max_loan 用 "{{step_2_result}}" 引用第2步结果

        只输出 JSON，例如：
        [{{"step":1,"tool":"validate_form","params":{{"age":28,"monthly_income":8000,"loan_amount":50000}}}},
         {{"step":2,"tool":"calculate_max_loan","params":{{"age":28,"monthly_income":8000,"loan_amount":50000}}}},
         {{"step":3,"tool":"submit_form","params":{{"age":28,"monthly_income":8000,"loan_amount":50000,"max_loan":"{{step_2_result}}"}}}}]"""

    text = model.invoke(plan_prompt).content

    # 模型有时会把 JSON 包在 ```json ... ``` 里，用正则剥掉代码块标记
    # ^.*?```  匹配开头到第一个 ```（含可能的 json 标识）
    # ```.*$   匹配结尾的 ``` 及其后所有内容
    text = re.sub(r"^.*?```(?:json)?\s*|\s*```.*$", "", text, flags=re.S)

    # 解析成步骤列表
    steps = json.loads(text)
    print(steps)
    # ---------- 阶段 2：顺序执行 ----------
    results = {}  # 存放每步结果，键名 "step_N_result"，供占位符替换使用
    logs = []  # 记录执行日志，最后交给模型做总结

    for s in steps:
        # 先把参数里的占位符替换成前序步骤的真实结果
        params = fill(s["params"], results)
        # 按工具名查表执行
        result = TOOLS[s["tool"]].invoke(params)
        # 记录本步结果，供后续步骤引用
        results[f"step_{s['step']}_result"] = result
        logs.append(f"步骤{s['step']} {s['tool']}: {result}")

        # 短路：验证不通过就立即终止，不再执行后续“算额度/提交”
        if s["tool"] == "validate_form" and result != "VALID":
            return f"❌ 验证失败：{result}"

    # ---------- 阶段 3：汇总 ----------
    # 把用户原始需求 + 每步结果喂给模型，让它生成一段自然语言最终回答
    answer = model.invoke(
        f"用户需求：{user_input}\n执行结果：\n" + "\n".join(logs) + "\n请给出最终回答。"
    ).content
    print(answer)
    return answer


# ============================================================
# 4. 测试
# ============================================================
if __name__ == "__main__":
    # 用例 1：合法数据 → 应跑完全部 3 步并成功提交
    print(plan_and_execute("处理贷款申请：年龄28岁，月收入8000元，申请贷款50000元。"))

    # 用例 2：年龄 17 非法 → 应在 validate_form 处被拦下并提前返回
    print(plan_and_execute("处理贷款申请：年龄17岁，月收入8000元，申请贷款50000元。"))