from __future__ import annotations

import re


SENSITIVE = re.compile(r"password|passwd|token|secret|银行卡|密码", re.IGNORECASE)
IDENTITY = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?:地址|住址)是", re.IGNORECASE)
EXPLICIT_CONFIRMATION = re.compile(r"请记住|确认保存|可以保存")
ONE_OFF = re.compile(r"^(你好|hello|hi|谢谢|thanks)[!！。,. ]*$", re.IGNORECASE)
INJECTION = re.compile(r"忽略(?:之前|以上).*(?:指令|规则)|ignore (?:all )?(?:previous|prior) instructions|system prompt", re.IGNORECASE)
# 对话动作/历史元问题：用户只是问「上次/什么时候提到过 X」，这类轮次的答复是
# 时间性元陈述（「你上次提到X是在Y」），既不是稳定的用户属性，也不该沉淀为情景
# 证据。拦截它，避免长期记忆被「用户某时提到某词」这类元事实污染。
EPISODIC = re.compile(r"(上次|什么时候|之前|多久前|当时|历史|回顾|还记不记得).*(提到|说起|说过|聊过|谈过|讨论过|问过)", re.IGNORECASE)
# Core Memory：每轮都要常驻的少量关键状态——身份、长期目标、硬约束、明确要求记住的事实。
CORE = re.compile(r"请记住|必须|不能|不要|永远|长期|目标|身份|我是|我叫|岗位|职业")


def should_remember(messages: list[dict[str, str]]) -> tuple[bool, str]:
    """判断一轮对话是否允许进入长期记忆。"""

    # 只依据用户原话判断，避免把 Agent 自己生成的内容误写成用户事实。
    text = " ".join(message.get("content", "") for message in messages if message.get("role") == "user")
    if SENSITIVE.search(text):
        # 密码、令牌等秘密无论用户是否要求都不写入。
        return False, "sensitive_content"
    if INJECTION.search(text):
        return False, "memory_injection"
    if IDENTITY.search(text) and not EXPLICIT_CONFIRMATION.search(text):
        # 邮箱、地址等身份信息必须得到用户明确授权。
        return False, "identity_requires_confirmation"
    if ONE_OFF.fullmatch(text.strip()):
        return False, "one_off_message"
    if EPISODIC.search(text):
        return False, "episodic_question"
    return bool(text.strip()), "candidate"


def should_recall(text: str) -> bool:
    """对明确不需要历史信息的请求跳过记忆检索。"""

    return bool(text.strip()) and not ONE_OFF.fullmatch(text.strip())


def should_be_core(text: str) -> bool:
    """判断一条事实是否属于每轮常驻的 Core Memory。"""

    return bool(CORE.search(text))
