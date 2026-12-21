import os
import json
from datetime import datetime
from langchain.tools import tool
from utils import setup_logger

logger = setup_logger("Tools")

@tool
def get_product_specs(product_id: str = "WatchX Pro") -> str:
    """读取产品真实技术参数（基于知识库）"""
    try:
        with open("knowledge/product_specs.md", "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return "电池续航5天，AMOLED屏幕，心率监测，5ATM防水"

@tool
def read_project_rules() -> str:
    """读取 AGENTS.md 文件，获取项目的核心约束和规范。"""
    try:
        with open("AGENTS.md", "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return "未找到 AGENTS.md 文件，请确保项目根目录存在该文件。"

@tool
def save_campaign(campaign_json: str) -> str:
    """将最终的多平台文案保存为JSON文件"""
    logger.info(f"📝 save_campaign 被调用，参数长度: {len(campaign_json)}")
    try:
        data = json.loads(campaign_json)
        filename = f"campaign_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(filename, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        logger.info(f"✅ 营销活动已保存至 {filename}")
        return f"✅ 已保存至 {filename}"
    except Exception as e:
        logger.error(f"保存失败: {e}")
        return f"保存失败: {e}"

@tool
def verify_seo_compliance(text: str, market: str = "us") -> str:
    """
    验证英文文案是否包含SEO关键词（美国市场）
    返回 PASS 或 FAIL + 原因
    """
    if market != "us":
        return "PASS"
    with open("knowledge/seo_guidelines.md", "r", encoding="utf-8") as f:
        guidelines = f.read()
    core_keywords = ["smartwatch", "fitness tracker", "health monitor"]
    found = any(kw in text.lower() for kw in core_keywords)
    if not found:
        return f"FAIL: 缺少核心SEO关键词，必须包含 {core_keywords} 之一"
    banned = ["best", "perfect", "incredible"]
    for bw in banned:
        if bw in text.lower():
            return f"FAIL: 包含禁用词 '{bw}'，违反广告规范"
    return "PASS"

@tool
def verify_cultural_compliance(text: str, market: str) -> str:
    """根据目标市场文化规范验证文案"""
    if market == "japan":
        if "お得" in text or "激安" in text:
            return "FAIL: 日本市场禁止使用'お得'/'激安'等夸大促销词汇"
    elif market == "germany":
        if "umweltfreundlich" in text and "nachhaltig" not in text:
            return "FAIL: 德国市场提及环保需同时提供可持续性说明"
    return "PASS"