import json
import os
import sys
import subprocess
import re
import tiktoken
from typing import Literal, TypedDict, List, Dict, Any
from datetime import datetime
from langgraph.graph import StateGraph, END
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from tools import get_product_specs, save_campaign, verify_seo_compliance, verify_cultural_compliance, \
    read_project_rules
from utils import setup_logger

logger = setup_logger("Graph")
enc = tiktoken.get_encoding("cl100k_base")


# ========== 状态定义 ==========
class CampaignState(TypedDict):
    product: str
    specs: str
    campaigns: Dict[str, Any]
    verification_results: List[str]
    retry_count: int  # 验证修复重试次数
    test_retry_count: int  # 测试修复重试次数
    messages: List[Any]
    current_subtask: str
    handoff_doc: str
    session_id: str
    test_feedback: str  # 测试失败时的错误信息
    test_passed: bool  # 测试是否通过


# ========== 上下文管理 ==========
class ContextManager:
    MAX_UTILIZATION = 0.6

    def __init__(self, state: CampaignState):
        self.state = state

    def get_utilization(self) -> float:
        total_tokens = 0
        for msg in self.state.get("messages", []):
            if hasattr(msg, "content"):
                total_tokens += len(enc.encode(msg.content))
        return total_tokens / 128000

    def needs_reset(self) -> bool:
        return self.get_utilization() > self.MAX_UTILIZATION


async def generate_handoff_doc(state: CampaignState, llm) -> str:
    prompt = f"""
请基于当前状态生成一份交接文档，供下一个会话继续执行。
内容必须包含：
1. 已完成：{state.get('campaigns', {})}
2. 当前进度：子任务 {state.get('current_subtask', '未知')}，重试次数 {state.get('retry_count', 0)}
3. 下一步：需要继续完成哪些验证或修复
4. 注意事项：已有的失败原因、特别约束
"""
    response = await llm.ainvoke([HumanMessage(content=prompt)])
    return response.content


# ========== 错误记录与知识库增强 ==========
def record_failure(failure_reason: str, context: dict):
    os.makedirs("error_logs", exist_ok=True)
    log_file = "error_logs/failures.json"
    try:
        with open(log_file, "r", encoding="utf-8") as f:
            logs = json.load(f)
    except:
        logs = []
    logs.append({
        "timestamp": datetime.now().isoformat(),
        "reason": failure_reason,
        "context": context
    })
    with open(log_file, "w", encoding="utf-8") as f:
        json.dump(logs, f, indent=2, ensure_ascii=False)
    logger.warning(f"已记录失败: {failure_reason}")


def auto_improve_knowledge(failure_reason: str):
    if "日本市场禁止使用" in failure_reason:
        with open("knowledge/us_cultural_guide.md", "a", encoding="utf-8") as f:
            f.write(f"\n- 补充规则: {failure_reason}\n")
        logger.info("已自动更新文化规范知识库")
    elif "SEO关键词缺失" in failure_reason:
        with open("knowledge/seo_guidelines.md", "a", encoding="utf-8") as f:
            f.write(f"\n- 补充关键词: 根据失败记录添加\n")
        logger.info("已自动更新 SEO 指南")


# ========== 辅助函数：从 LLM 响应中提取 JSON ==========
def extract_json_from_response(content: str) -> dict | None:
    """从可能包含 markdown 或额外文本的响应中提取 JSON 对象"""
    content = content.strip()
    try:
        return json.loads(content)
    except:
        pass
    json_block = re.search(r'```json\s*(.*?)\s*```', content, re.DOTALL)
    if json_block:
        try:
            return json.loads(json_block.group(1))
        except:
            pass
    start = content.find('{')
    end = content.rfind('}') + 1
    if start != -1 and end > start:
        try:
            return json.loads(content[start:end])
        except:
            pass
    return None


# ========== 节点函数 ==========
def plan_node(state: CampaignState):
    logger.info("📋 子任务1: 读取项目规则并获取产品规格")
    llm = ChatOpenAI(api_key=os.getenv("DASHSCOPE_API_KEY"), model="qwen-max",
                     base_url="https://dashscope.aliyuncs.com/compatible-mode/v1")

    # 1. 读取 AGENTS.md 规则
    rules = read_project_rules.invoke({})
    # 将规则作为系统消息存入状态
    messages = [AIMessage(content=f"【项目规则】\n{rules}\n\n请严格遵守以上规则。")]

    # 2. 获取产品规格
    llm_with_tool = llm.bind_tools([get_product_specs])
    response = llm_with_tool.invoke([
        HumanMessage(content=f"请调用 get_product_specs 获取产品 '{state['product']}' 的规格")
    ])
    if response.tool_calls:
        tool_call = response.tool_calls[0]
        specs = get_product_specs.invoke(tool_call["args"])
        messages.extend([response, ToolMessage(content=specs, tool_call_id=tool_call["id"])])
        return {
            "specs": specs,
            "messages": messages,
            "current_subtask": "generate"
        }
    else:
        return {"specs": response.content, "messages": messages, "current_subtask": "generate"}


def generate_node(state: CampaignState):
    logger.info("✍️ 子任务2: 生成多市场文案")
    llm = ChatOpenAI(api_key=os.getenv("DASHSCOPE_API_KEY"), model="qwen-max",
                     base_url="https://dashscope.aliyuncs.com/compatible-mode/v1")
    # 将之前存储的规则消息加入上下文
    rules_context = ""
    for msg in state.get("messages", []):
        if hasattr(msg, "content") and "【项目规则】" in msg.content:
            rules_context = msg.content
            break
    system_prompt = f"""
{rules_context}

基于以下规格，生成 JSON 格式的多市场文案。不要输出任何额外文字。
规格：{state['specs']}
输出格式：
{{
  "product": "WatchX Pro",
  "campaigns": {{
    "us": {{"amazon": "...", "google": "..."}},
    "japan": {{"amazon": "...", "google": "..."}},
    "germany": {{"amazon": "...", "google": "..."}}
  }}
}}

**关键要求**：
- 美国市场（us）的文案中必须**精确包含**以下关键词之一：'smartwatch'、'fitness tracker'、'health monitor'。
  不要只用产品名 'WatchX Pro' 替代这些词。
- **禁止使用**以下词汇：perfect, best, incredible, amazing。
- 日本市场（japan）使用日语，不得出现「お得」「激安」。
- 德国市场（germany）使用德语。
- 每条文案不超过 200 字。
"""
    response = llm.invoke([HumanMessage(content=system_prompt)])
    content = response.content.strip()
    campaigns = extract_json_from_response(content)
    if campaigns is not None:
        return {"campaigns": campaigns, "current_subtask": "verify"}
    else:
        logger.error("JSON 解析失败，使用空结构")
        return {"campaigns": {"product": "WatchX Pro", "campaigns": {}}, "current_subtask": "verify"}


def verify_node(state: CampaignState):
    logger.info("🔍 子任务3: 验证合规性")
    campaigns = state["campaigns"].get("campaigns", {})
    results = []
    for market, texts in campaigns.items():
        for platform in ["amazon", "google"]:
            text = texts.get(platform, "")
            if not text:
                continue
            if market == "us":
                seo = verify_seo_compliance.invoke({"text": text, "market": "us"})
                results.append(f"US {platform} SEO: {seo}")
                if "FAIL" in seo:
                    record_failure(seo, {"market": market, "platform": platform, "text": text[:100]})
                    auto_improve_knowledge(seo)
            # 文化合规检查（所有市场）
            cultural = verify_cultural_compliance.invoke({"text": text, "market": market})
            results.append(f"{market.upper()} {platform} culture: {cultural}")
            if "FAIL" in cultural:
                record_failure(cultural, {"market": market, "platform": platform, "text": text[:100]})
                auto_improve_knowledge(cultural)
    return {"verification_results": results, "current_subtask": "decide"}


def should_repair(state: CampaignState) -> Literal["repair", "save"]:
    fails = [r for r in state.get("verification_results", []) if "FAIL" in r]
    if fails and state.get("retry_count", 0) < 2:
        logger.info(f"验证失败，准备修复 (重试次数 {state.get('retry_count', 0) + 1}/2)")
        return "repair"
    else:
        if fails:
            logger.warning(f"重试次数已达上限，仍有失败，强制保存当前文案")
        else:
            logger.info("验证全部通过，准备保存")
        return "save"


def repair_node(state: CampaignState):
    logger.info("🔧 子任务4: 修复文案")
    issues = "\n".join(state["verification_results"])
    llm = ChatOpenAI(api_key=os.getenv("DASHSCOPE_API_KEY"), model="qwen-max",
                     base_url="https://dashscope.aliyuncs.com/compatible-mode/v1")
    prompt = f"""
验证失败：{issues}

**强制修复要求**：
- 删除所有禁用词：perfect, best, incredible, amazing。
- 美国市场文案中必须精确包含以下关键词之一：'smartwatch'、'fitness tracker'、'health monitor'。
- 输出必须是**纯 JSON**，不要有任何额外解释或 markdown 标记。

请基于产品规格修复下面的文案，输出完整 JSON。
规格：{state['specs']}
当前文案：{json.dumps(state['campaigns'], ensure_ascii=False)}
"""
    response = llm.invoke([HumanMessage(content=prompt)])
    content = response.content.strip()
    new_campaigns = extract_json_from_response(content)
    if new_campaigns is not None:
        logger.info("修复成功，JSON 解析通过")
        return {
            "campaigns": new_campaigns,
            "retry_count": state.get("retry_count", 0) + 1,
            "current_subtask": "verify"
        }
    else:
        logger.warning("第一次修复 JSON 解析失败，尝试第二次修复（简化提示）")
        prompt2 = f"""
修复以下文案：删除禁用词（perfect, best, incredible, amazing）。只输出 JSON，不要有其他文字。
当前文案：{json.dumps(state['campaigns'], ensure_ascii=False)[:1500]}
输出 JSON：
"""
        response2 = llm.invoke([HumanMessage(content=prompt2)])
        content2 = response2.content.strip()
        new_campaigns2 = extract_json_from_response(content2)
        if new_campaigns2 is not None:
            logger.info("第二次修复成功")
            return {
                "campaigns": new_campaigns2,
                "retry_count": state.get("retry_count", 0) + 1,
                "current_subtask": "verify"
            }
        else:
            logger.error("修复后 JSON 解析仍然失败，保留原文案")
            return {"retry_count": state.get("retry_count", 0) + 1, "current_subtask": "verify"}


def save_node(state: CampaignState):
    logger.info("💾 保存最终文案")
    campaigns_json = json.dumps(state["campaigns"], ensure_ascii=False)
    save_campaign.invoke({"campaign_json": campaigns_json})
    return {"current_subtask": "test", "test_passed": False, "test_retry_count": 0}  # 进入测试节点


def test_node(state: CampaignState):
    """硬约束：运行 pytest，如果失败则触发修复"""
    logger.info("🧪 硬约束：运行测试")
    if not os.path.exists("tests"):
        logger.warning("tests 目录不存在，跳过测试")
        return {"current_subtask": "done", "test_passed": True}

    # 关键：指定 encoding='utf-8' 和 errors='replace'
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/", "-q", "--tb=no"],
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace'
    )
    if result.returncode == 0:
        logger.info("✅ 测试全部通过")
        return {"current_subtask": "done", "test_passed": True}
    else:
        test_retry = state.get("test_retry_count", 0)
        if test_retry < 2:
            logger.warning(f"测试失败，进入修复 (第 {test_retry + 1}/2 次)")
            record_failure(f"测试失败: {result.stderr[:200]}", {"state": state.get("campaigns", {})})
            return {
                "current_subtask": "repair_from_test",
                "test_feedback": result.stderr,
                "test_retry_count": test_retry + 1,
                "test_passed": False
            }
        else:
            logger.error("测试修复重试次数已达上限，强制结束")
            return {"current_subtask": "done", "test_passed": False}


def repair_from_test_node(state: CampaignState):
    """根据测试失败信息修复文案"""
    logger.info("🔁 反馈回路：根据测试失败修复文案")
    llm = ChatOpenAI(api_key=os.getenv("DASHSCOPE_API_KEY"), model="qwen-max",
                     base_url="https://dashscope.aliyuncs.com/compatible-mode/v1")
    prompt = f"""
测试失败，错误信息：{state.get('test_feedback', '')}
请修复文案，输出完整 JSON。
当前文案：{json.dumps(state['campaigns'], ensure_ascii=False)}
产品规格：{state['specs']}
"""
    response = llm.invoke([HumanMessage(content=prompt)])
    content = response.content.strip()
    new_campaigns = extract_json_from_response(content)
    if new_campaigns is not None:
        return {
            "campaigns": new_campaigns,
            "current_subtask": "test"  # 修复后重新测试
        }
    else:
        logger.error("修复后 JSON 解析失败，保留原文案，仍尝试重新测试")
        return {"current_subtask": "test"}


def handoff_node(state: CampaignState):
    llm = ChatOpenAI(api_key=os.getenv("DASHSCOPE_API_KEY"), model="qwen-max",
                     base_url="https://dashscope.aliyuncs.com/compatible-mode/v1")
    import asyncio
    doc = asyncio.run(generate_handoff_doc(state, llm))
    logger.info(f"交接文档已生成：\n{doc}")
    return {"handoff_doc": doc, "messages": [AIMessage(content=f"交接文档：{doc}")]}


# ========== 构建图 ==========
def build_graph():
    workflow = StateGraph(CampaignState)
    workflow.add_node("plan", plan_node)
    workflow.add_node("generate", generate_node)
    workflow.add_node("verify", verify_node)
    workflow.add_node("repair", repair_node)
    workflow.add_node("save", save_node)
    workflow.add_node("test", test_node)
    workflow.add_node("repair_from_test", repair_from_test_node)
    workflow.add_node("handoff", handoff_node)

    workflow.set_entry_point("plan")
    workflow.add_edge("plan", "generate")
    workflow.add_edge("generate", "verify")
    workflow.add_conditional_edges("verify", should_repair, {"repair": "repair", "save": "save"})
    workflow.add_edge("repair", "verify")
    workflow.add_edge("save", "test")
    workflow.add_conditional_edges(
        "test",
        lambda s: "repair_from_test" if s.get("current_subtask") == "repair_from_test" else "done",
        {
            "repair_from_test": "repair_from_test",
            "done": END
        }
    )
    workflow.add_edge("repair_from_test", "test")
    # handoff 节点未接入主流程，可后续扩展
    return workflow.compile()