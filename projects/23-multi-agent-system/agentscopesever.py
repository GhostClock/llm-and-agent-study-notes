# -*- coding: utf-8 -*-
"""
多智能体招聘 JD 生产流水线 —— AgentScope 2.x (FunctionTool 包装版)
====================================================================
AgentScope Python 版没有 @tool 装饰器。正确的方式是：
1. 定义一个普通的 async 函数，内部 await 专员 Agent。
2. 用 FunctionTool 包装这个函数，显式指定工具名和描述。
3. 把 FunctionTool 实例交给主管的 Toolkit。
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

from agentscope.agent import Agent, ReActConfig
from agentscope.credential import OpenAICredential
from agentscope.message import Msg, UserMsg
from agentscope.model import OpenAIChatModel
from agentscope.permission import PermissionBehavior, PermissionDecision
from agentscope.tool import Toolkit, FunctionTool

BASE_DIR = Path(__file__).resolve().parent
CONFIG_DIR = BASE_DIR / "config"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

load_dotenv(BASE_DIR / ".env")


def build_model() -> OpenAIChatModel:
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        raise ValueError("缺少 DEEPSEEK_API_KEY，请在 .env 文件中配置")
    # AgentScope 2.x 的 OpenAIChatModel:
    #   - base_url 放在 OpenAICredential 上
    #   - 生成参数放在 parameters (OpenAIChatModel.Parameters) 里
    #   - formatter 不传时默认就是 OpenAIChatFormatter
    return OpenAIChatModel(
        credential=OpenAICredential(
            api_key=api_key,
            base_url="https://api.deepseek.com/v1",
        ),
        model="deepseek-v4-flash",
        parameters=OpenAIChatModel.Parameters(temperature=0.7),
        stream=False,
    )


def load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def build_system_prompt(agent_cfg: dict, task_cfg: dict) -> str:
    return (
        f"你是{agent_cfg['role']}。\n"
        f"你的目标:{agent_cfg['goal']}\n"
        f"你的背景:{agent_cfg['backstory']}\n"
        f"\n"
        f"当前任务:{task_cfg['description']}\n"
        f"交付标准:{task_cfg['expected_output']}\n"
        f"\n"
        f"只输出你的成果本身,不要寒暄、不要复述上游原文,全程使用中文。"
    )


def build_specialists(model: OpenAIChatModel, agents_cfg: dict, tasks_cfg: dict):
    stages = []
    for task_cfg in tasks_cfg.values():
        name = task_cfg["agent"]
        agent_cfg = agents_cfg[name]
        agent = Agent(
            name=name,
            system_prompt=build_system_prompt(agent_cfg, task_cfg),
            model=model,
            toolkit=None,
            react_config=ReActConfig(max_iters=20),
        )
        stages.append((name, agent_cfg, task_cfg, agent))
    return stages


# ========== 核心替换：用 FunctionTool 包装专员 ==========
def _make_delegate(
    specialist_agent: Agent,
    name: str,
    output_store: dict[str, str],
):
    """为单个专员生成 delegate 函数。

    注意:不能用 def delegate(..., _agent=xxx) 这种默认参数绑定的写法,
    否则 FunctionTool 会把 _agent 也提取进工具的 JSON Schema 里。
    用工厂函数产生独立闭包即可,既避免 late binding,又保持 Schema 干净。
    """

    async def delegate(instruction: str) -> str:
        """将完整任务指令交给专员执行，返回其产出文本。

        Args:
            instruction: 完整的上游素材与具体要求
        """
        reply: Msg = await specialist_agent.reply(
            UserMsg(name="supervisor", content=instruction)
        )
        text = reply.get_text_content()
        # 边执行边落盘，完全绕开对事件流字段的依赖
        if text and text.strip():
            output_store[name] = text
            print(f"   ✅ {name} 完成，产出 {len(text)} 字")
        return text or ""

    return delegate


def build_supervisor_toolkit(stages, output_store: dict[str, str]) -> Toolkit:
    """
    AgentScope 的 FunctionTool 可以包装普通函数。
    这里为每个专员创建一个 async 函数，内部 await 专员 Agent，
    把产出同时返回给主管、并存入 output_store 供终稿提取。
    """
    tools = []

    for name, agent_cfg, task_cfg, specialist_agent in stages:
        description = (
            f"{agent_cfg['role']}。职责:{task_cfg['description']}。"
            f"交付标准:{task_cfg['expected_output']}。"
            f"调用时请在 instruction 参数中给出完整的上游素材与具体要求。"
        )

        delegate = _make_delegate(specialist_agent, name, output_store)

        tool = FunctionTool(
            delegate,
            name=name,          # 工具名 = 专员名，与 tasks.yaml 顺序对应
            description=description,
            # 自定义 FunctionTool 默认行为是 ASK(等用户确认)，
            # 这里显式放行，否则主管调用工具时会阻塞。
            permission=PermissionDecision(
                behavior=PermissionBehavior.ALLOW,
                message=f"{name} 专员调用已允许",
            ),
        )
        tools.append(tool)

    return Toolkit(tools=tools)


def build_supervisor_prompt(supervisor_cfg: dict, stages) -> str:
    workers = "\n".join(
        f"  - {name}:{agent_cfg['role']} —— {task_cfg['description']}"
        for name, agent_cfg, task_cfg, _ in stages
    )
    workflow = " → ".join(name for name, _, _, _ in stages)
    return (
        supervisor_cfg["prompt"]
        .replace("{workers}", workers)
        .replace("{workflow}", workflow)
    )


def build_supervisor(model, toolkit, prompt: str, supervisor_cfg: dict) -> Agent:
    return Agent(
        name=supervisor_cfg["name"],
        system_prompt=prompt,
        model=model,
        toolkit=toolkit,
        react_config=ReActConfig(max_iters=50),
    )


async def main() -> None:
    model = build_model()

    agents_cfg = load_yaml(CONFIG_DIR / "agents.yaml")
    tasks_cfg = load_yaml(CONFIG_DIR / "tasks.yaml")
    supervisor_cfg = agents_cfg.pop("supervisor")

    stages = build_specialists(model, agents_cfg, tasks_cfg)

    # 关键：用一个外部字典收集各专员产出，终稿从这里取
    output_store: dict[str, str] = {}

    toolkit = build_supervisor_toolkit(stages, output_store)
    prompt = build_supervisor_prompt(supervisor_cfg, stages)
    app = build_supervisor(model, toolkit, prompt, supervisor_cfg)

    job_requirement = (
        "招聘资深Python后端工程师\n"
        "要求5年以上开发经验,精通FastAPI、Django,熟悉PostgreSQL、Redis,"
        "高并发开发经验优先,本科计算机专业,良好沟通协作。"
    )

    order = [name for name, _, _, _ in stages]

    print("=" * 72)
    print("多智能体招聘 JD 生成 —— AgentScope (FunctionTool 包装)")
    print("=" * 72)
    print(f"专员: {' → '.join(order)}")
    print(f"主管: {supervisor_cfg['name']}")
    print("=" * 72)

    # 运行主管。专员产出会通过 delegate 函数边跑边存入 output_store
    final_reply: Msg = await app.reply(
        UserMsg(name="user", content=job_requirement)
    )
    supervisor_summary = final_reply.get_text_content()

    # 终稿：取最后一棒（platform_adapter），不用主管总结
    final_agent = order[-1]
    deliverable = output_store.get(final_agent, "")

    # 落盘
    outputs_dir = BASE_DIR / "outputs"
    outputs_dir.mkdir(exist_ok=True)
    for idx, name in enumerate(order, start=1):
        (outputs_dir / f"{idx:02d}_{name}.md").write_text(
            output_store.get(name, ""), encoding="utf-8"
        )

    print("\n" + "=" * 72)
    print("【主管流程总结】(仅展示,不作为终稿)")
    print("=" * 72)
    print(supervisor_summary)

    print("\n" + "=" * 72)
    print(f"【最终成果：多平台 JD　　（来自 {final_agent}）】")
    print("=" * 72)
    print(deliverable[:800], "..." if len(deliverable) > 800 else "")

    out_file = BASE_DIR / "output_multiplatform_jd2.md"
    out_file.write_text(deliverable, encoding="utf-8")
    print(f"\n✅ 终稿已保存到: {out_file}")
    print(f"✅ 各阶段产出已保存到: {outputs_dir}")


if __name__ == "__main__":
    asyncio.run(main())