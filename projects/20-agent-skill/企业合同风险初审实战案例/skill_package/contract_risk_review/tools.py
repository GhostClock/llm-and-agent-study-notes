"""自定义工具：企业私有风控计分逻辑（课程第二章 · 自定义工具）

assess_clause 是企业独有的私有业务规则（内部风控口径），通用工具无法覆盖，
因此手动开发封装、注册给 Agent 使用 —— 高度定制、私有化、灵活补位。
"""
from pathlib import Path

from langchain_core.tools import tool

REFERENCE = Path(__file__).parent / "reference"
RULES_FILE = REFERENCE / "risk_rules.md"


def load_rules_table() -> list[dict]:
    """解析 reference/risk_rules.md 表格为结构化规则列表（单一事实来源）。

    与 MCP risk-rule-db 服务共用同一份规则表，保证「本地披露 = 远程企业库」口径一致。
    """
    rules = []
    if not RULES_FILE.exists():
        return rules
    for line in RULES_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("|") and not line.startswith("| 等级"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) >= 4 and cells[0] in {"高", "中", "低"}:
                rules.append({
                    "level": cells[0],
                    "keyword": cells[1],
                    "desc": cells[2],
                    "suggestion": cells[3],
                })
    return rules


@tool
def assess_clause(clause_text: str) -> str:
    """评估单个合同条款的风险等级。

    按企业风控规则库计分，返回：风险等级（高/中/低）+ 风险说明 + 修改建议。
    参数 clause_text 为条款原文（建议包含条款主题与关键内容）。
    """
    rules = load_rules_table()
    hits = [r for r in rules if r["keyword"] in clause_text]
    if not hits:
        return "低风险：未命中企业风控规则库，建议常规关注。"
    lines = []
    for r in hits:
        lines.append(
            f"[{r['level']}风险] 命中规则「{r['keyword']}」：{r['desc']}。"
            f"修改建议：{r['suggestion']}"
        )
    return "\n".join(lines)


# ========== MCP 故障时的本地降级工具（兜底机制） ==========

@tool
def parse_document_local(path: str) -> str:
    """[兜底] 解析文档为纯文本（MCP doc-parser 不可用时的本地替代实现）。"""
    p = Path(path)
    if not p.exists():
        return f"错误：文件不存在 {path}"
    return p.read_text(encoding="utf-8", errors="ignore")


@tool
def query_risk_rule_local(keyword: str) -> str:
    """[兜底] 按关键词查询企业风控规则库（MCP risk-rule-db 不可用时的本地替代实现）。"""
    if not RULES_FILE.exists():
        return "规则库文件缺失"
    text = RULES_FILE.read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if keyword in ln]
    return "\n".join(lines) if lines else f"规则库未命中：{keyword}"
