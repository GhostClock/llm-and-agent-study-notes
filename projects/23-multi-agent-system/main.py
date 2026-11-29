# -*- coding: utf-8 -*-
"""
多智能体招聘 JD 生产流水线 —— LangChain 1.x 实现(子智能体即工具)
====================================================================


一句话概括这个文件在做的事:

    每个专员 = create_agent(name=...)  →  包成 @tool  →  主管 = create_agent(tools=[那 4 个工具])

--------------------------------------------------------------------
一、为什么要「把专员包成工具」?
--------------------------------------------------------------------
langchain.agents 只导出 create_agent,并不提供 create_supervisor 之类的
主管构造函数(那是另一个独立包 langgraph-supervisor 提供的能力)。

LangChain 1.x 官方的多智能体写法就是「子智能体即工具」(subagents-as-tools),
而且这是框架**显式支持**的,不是我们自己想出来的变通:

    create_agent(name=...) 会把名字写进运行配置的 lc_agent_name,
    当这个 agent 被某个「工具调用」触发时,运行时即判定发生了
    子智能体(subagent)调度。

源码依据:langchain/agents/_subagent_transformer.py,其注释原文:

    Detects subagents via the `lc_agent_name` transition ...
    `create_agent(name=...)` binds `lc_agent_name` into the run config

因此本实现不依赖 langgraph-supervisor,只用 langchain / langchain_core。

--------------------------------------------------------------------
二、拓扑结构
--------------------------------------------------------------------

              ┌────────────────────┐
              │   supervisor       │  create_agent(tools=[4 个专员])
              └─────────┬──────────┘
        ┌──────────┬────┴────┬───────────┐
   requirement_  jd_      seo_      platform_
     analyst     writer   optimizer   adapter
        └──────────┴────┬────┴───────────┘    ← 每个专员是一个 @tool
                        ▼                       以 ToolMessage 形式返回产出

注意一个容易混淆的点:这个拓扑下**只有一张 LangGraph 图**(主管自己的)。
4 个专员并不是图里的节点,而是主管 `tools=[...]` 里的 4 个工具。

--------------------------------------------------------------------
三、运行方式
--------------------------------------------------------------------
    D:\\llmsvirtualenv\\Scripts\\python.exe main.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

# create_agent:LangChain 1.x 创建智能体的统一入口(Agent 构造函数的替代品)。
# 它返回的其实是一张编译好的 LangGraph 图(CompiledStateGraph),
# 说明 LangChain 1.x 底层就是跑在 LangGraph 上的。
from langchain.agents import create_agent

# init_chat_model:模型初始化的统一入口。给定 "提供商:模型名" 就能拿到对应的
# ChatModel 实例,省去 import 各家 SDK 的包装类。
from langchain.chat_models import init_chat_model

# tool:把普通 Python 函数变成 Agent 可调用的工具。
# 它会读取【函数签名】生成参数 schema,读取【描述】生成工具说明。
from langchain.tools import tool

# 消息类型。LangChain 里 Agent 的一次「发言」都是某种 Message 对象:
#   AIMessage   —— 模型说的话,可能带 tool_calls(表示"我要调用工具")
#   ToolMessage —— 工具执行完的返回值,带回给模型
# 后面解析运行过程就是靠区分这两类消息。
from langchain_core.messages import AIMessage, ToolMessage

# __file__ 是这个脚本自身路径;resolve() 解析成绝对路径,.parent 取所在目录。
# 全部用绝对路径定位配置和产出,好处是「在哪个目录下敲命令都能跑」。
BASE_DIR = Path(__file__).resolve().parent
CONFIG_DIR = BASE_DIR / "config"

# Windows 控制台默认编码是 GBK,而我们的输出里有中文、emoji 和 Markdown。
# 不强制成 UTF-8 的话,打印中文会变成乱码(问号或方块)。
# hasattr 判断是为了兼容那些没有 reconfigure 属性的输出流(比如被重定向时)。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 读取 .env 里的 DEEPSEEK_API_KEY 等变量,写进 os.environ。
# 传绝对路径是为了不受当前工作目录影响。
load_dotenv(BASE_DIR / ".env")


# ========== 1. 大模型 ==========
def build_model():
    """
    创建整个流水线共用的模型实例(对应原 CrewAI 版里共用的 deepseek_llm)。

    DeepSeek 提供的是 OpenAI 兼容接口,所以这里用 model_provider="openai",
    再通过 openai_api_base 把请求打到 DeepSeek 的地址 —— 这是接入国内模型
    最省事的通用套路,换成通义/Kimi/智谱同理。
    """
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        # 早失败早报错:与其等第一次调用模型时抛一堆底层异常,不如在这里直说。
        raise ValueError("缺少 DEEPSEEK_API_KEY,请在 .env 文件中配置")

    return init_chat_model(
        # 第 1 个位置参数是模型名。注意这里必须给 DeepSeek 的模型名,
        # 不能用 gpt-4 之类,因为最终是发给 api.deepseek.com 的。
        "deepseek-v4-flash",
        # 告诉 init_chat_model 用哪个供应商的实现类(ChatOpenAI)。
        model_provider="openai",
        # 下面三个是 ChatOpenAI 特有的参数,init_chat_model 会原样透传:
        openai_api_base="https://api.deepseek.com/v1",  # 把请求指向 DeepSeek
        openai_api_key=api_key,
        temperature=0.7,   # 0.7 偏高,写招聘文案需要一点文采,不宜太死板
        timeout=60,        # 单次请求超时(秒)。文案较长,默认值容易超时
        max_tokens=4096,   # 单次回复上限。适配平台那一步输出最长,别给太小
    )


def load_yaml(path: Path) -> dict[str, Any]:
    """读一个 YAML 配置文件成字典。指定 utf-8 是因为文件里有中文。"""
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


# ========== 2. 拼装各专员的 system_prompt ==========
def build_system_prompt(agent_cfg: dict, task_cfg: dict) -> str:
    """
    把 YAML 里的配置拼成一段完整的 system_prompt。

    system_prompt 是 Agent 的「人设 + 职责说明书」,每次调用模型都会带上。
    这里等于把 CrewAI 的两种概念合并到了一处:
      Agent 的 role / goal / backstory  —— 你是谁
      Task 的 description / expected_output —— 你要干什么、做到什么程度

    CrewAI 用 Task 对象在运行时传递这些信息;LangChain 没有 Task 这个类,
    最直接的做法就是把它固化进 system_prompt。
    """
    return (
        f"你是{agent_cfg['role']}。\n"
        f"你的目标:{agent_cfg['goal']}\n"
        f"你的背景:{agent_cfg['backstory']}\n"
        f"\n"
        f"当前任务:{task_cfg['description']}\n"
        f"交付标准:{task_cfg['expected_output']}\n"
        f"\n"
        # 最后这句是「输出约束」。不加的话模型很容易在开头寒暄
        # ("好的,我来为您分析..."),或把上游原文整段复述一遍,
        # 既浪费 token 又干扰下游。
        f"只输出你的成果本身,不要寒暄、不要复述上游原文,全程使用中文。"
    )


# ========== 3. 建专员:每个都是一张 create_agent 图 ==========
def build_specialists(model, agents_cfg: dict, tasks_cfg: dict):
    """
    给每个任务建一个专员 Agent。

    返回 stages 列表,每项是四元组 (name, agent_cfg, task_cfg, agent)。
    顺序 = tasks.yaml 里的条目顺序,这个顺序后面既用于生成主管提示词,
    也用于确定"哪一棒是终稿"。

    注意这里遍历的是 tasks_cfg 而不是 agents_cfg —— 因为
    tasks.yaml 的条目顺序才是业务上的工作流顺序,agents.yaml 只是个"人员名册"。
    """
    stages = []
    for task_cfg in tasks_cfg.values():
        # tasks.yaml 里每个任务用 agent 字段指明由谁来干,这就是两个配置文件的关联点。
        name = task_cfg["agent"]
        agent_cfg = agents_cfg[name]

        agent = create_agent(
            model=model,
            # tools=None:这 4 个专员都是「纯 LLM 工作者」,不需要外部工具,
            # 只靠自己的人设和上游素材完成写作。给了工具反而会让它分心去调用。
            tools=None,
            system_prompt=build_system_prompt(agent_cfg, task_cfg),
            # 关键参数!name 不只是个标签,它会被写进运行配置的 lc_agent_name,
            # 框架据此认定"这是一次子智能体调度"。名字请用合法的标识符风格
            # (字母数字下划线),别用中文或空格。
            name=name,
        )
        stages.append((name, agent_cfg, task_cfg, agent))
    return stages


# ========== 4. 把专员包成工具 ==========
def message_text(msg) -> str:
    """
    把消息内容规整成纯文本。

    为什么要这么麻烦?因为 message.content 有两种形态:
      - 普通文本模型返回 str,例如 "这是分析报告..."
      - 支持多模态/带思考的模型可能返回内容块列表,
        例如 [{"type": "text", "text": "..."}, {"type": "image", ...}]
    下游要统计字数、写文件,所以统一压成字符串比较省事。
    """
    content = getattr(msg, "content", "")
    if isinstance(content, list):
        return "".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        )
    return content or ""  # content 可能是 None,兜底成空串


def preview(text: str, limit: int = 180) -> str:
    """截一小段文本做控制台预览。

    先用 split()/join() 把所有空白(含换行)压成单个空格,
    否则多行 Markdown 打到终端里会把版面撑得很难看。
    """
    flat = " ".join(text.split())
    return flat[:limit] + ("..." if len(flat) > limit else "")


def make_specialist_tool(name: str, description: str, agent):
    """
    把一个专员 Agent 包成工具 —— 这是整个方案的核心手法。

    ── 为什么要让工具名 = 专员名? ──────────────────────────────
    主管调用工具后,产出是以 ToolMessage 回到消息流里的。
    我们把工具名设成和专员名一致,就能用 msg.name 反查"这一棒是谁干的",
    进而打印进度、把产出落到对应文件。名字对不上,进度里就全是 "?"。

    ── @tool 装饰器是怎么把函数变工具的? ──────────────────────
    它读取两处信息来告诉模型"这个工具是干嘛的、要传什么参数":
      1. 函数签名 def delegate(task: str) -> str
         -> 生成参数 schema:有一个必填字符串参数 task
      2. 工具描述
         -> 这里我们显式传了 description=...,**它会覆盖函数自己的 docstring**
            所以下面那句 docstring 只是给人看的注释,不会进模型提示词。
    """

    # @tool(名字, description=描述) 里的第一个位置参数就是工具名,
    # 它覆盖了函数名 delegate —— 模型看到的工具名是 name,不是 delegate。
    @tool(name, description=description)
    def delegate(task: str) -> str:
        """task: 交给该专员的完整指令,请把上游素材和具体要求都写清楚。"""
        # 在工具内部直接调用那个专员的图。
        # 注意两点:
        #   1. 入参必须是 {"messages": [...]} 这种图状态结构,不能直接传字符串
        #   2. 专员是"一问一答"式的,所以这里只取最后一条消息作为产出
        #
        # 每次调用都是全新会话(没有历史),所以上游素材必须由主管在 task
        # 参数里完整带进来 —— 这正好对应 CrewAI 里 Task(context=[...]) 的作用。
        result = agent.invoke({"messages": [{"role": "user", "content": task}]})
        return message_text(result["messages"][-1])

    return delegate


def build_specialist_tools(stages):
    """
    给每个专员生成一个工具。

    工具描述拼接了 role + 职责 + 交付标准,因为这是**主管唯一能看到的信息** ——
    主管靠这段文字判断"这件事该派给谁"。描述写得含糊,主管就会派错人。
    最后一句是给调用方的提示:要求它在 task 参数里带上完整上游素材。
    """
    tools = []
    for name, agent_cfg, task_cfg, _agent in stages:
        description = (
            f"{agent_cfg['role']}。职责:{task_cfg['description']}。"
            f"交付标准:{task_cfg['expected_output']}。"
            f"调用时请在 task 参数中给出完整的上游素材与具体要求。"
        )
        tools.append(make_specialist_tool(name, description, _agent))
    return tools


# ========== 5. 主管:一个普通的 create_agent,tools 就是 4 个专员 ==========
def build_supervisor_prompt(supervisor_cfg: dict, stages) -> str:
    """
    生成主管的 system_prompt。

    模板存在 agents.yaml 的 supervisor.prompt 里,这里只负责把两个占位符填上:
      {workers}  —— 团队成员清单(名字 + 角色 + 职责)
      {workflow} —— 标准工作流顺序,例如 a → b → c → d

    为什么要动态生成而不是写死?因为专员的名字和顺序都来自 YAML,
    写死的话改配置就会和提示词对不上,而且两份信息容易漂移。
    """
    workers = "\n".join(
        f"  - {name}:{agent_cfg['role']} —— {task_cfg['description']}"
        for name, agent_cfg, task_cfg, _ in stages
    )
    workflow = " → ".join(name for name, _, _, _ in stages)

    # 用 replace 而不是 str.format:提示词模板里可能含其它花括号,
    # format 会把它们也当占位符然后报 KeyError。
    return (
        supervisor_cfg["prompt"]
        .replace("{workers}", workers)
        .replace("{workflow}", workflow)
    )


def build_supervisor(model, tools, prompt: str, supervisor_cfg: dict):
    """
    创建主管 Agent。

    它和专员用的是同一个 create_agent,唯一区别是 tools 非空。
    "主管"这个身份完全来自 system_prompt 的描述和手里握着的这批工具,
    框架层面并没有特殊的 Supervisor 类 —— 这正是「子智能体即工具」的简洁之处。
    """
    return create_agent(
        model=model,
        tools=tools,          # 4 个专员,就是主管的全部"手下"
        system_prompt=prompt,
        name=supervisor_cfg["name"],
    )


# ========== 6. 主流程 ==========
def main() -> None:
    # ---- 6.1 准备:模型 + 配置 + 组装图 ----
    model = build_model()

    # agents.yaml 里既有 4 个专员,也有一个 supervisor 段。
    # pop 把它单独取出来,这样剩下的就纯粹是专员名册了。
    agents_cfg = load_yaml(CONFIG_DIR / "agents.yaml")
    tasks_cfg = load_yaml(CONFIG_DIR / "tasks.yaml")
    supervisor_cfg = agents_cfg.pop("supervisor")

    # 组装顺序:专员 -> 工具 -> 主管提示词 -> 主管
    # 注意主管必须最后建,因为它的 tools 依赖前面建好的专员。
    stages = build_specialists(model, agents_cfg, tasks_cfg)
    tools = build_specialist_tools(stages)
    prompt = build_supervisor_prompt(supervisor_cfg, stages)
    app = build_supervisor(model, tools, prompt, supervisor_cfg)

    # ---- 6.2 输入:待处理的岗位需求 ----
    # 这就是整条流水线的"原材料"。用户只给这一句话,
    # 后面 4 个专员接力把它加工成多平台招聘文案。
    job_requirement = (
        "招聘资深Python后端工程师\n"
        "要求5年以上开发经验,精通FastAPI、Django,熟悉PostgreSQL、Redis,"
        "高并发开发经验优先,本科计算机专业,良好沟通协作。"
    )

    print("=" * 72)
    print("多智能体招聘 JD 生成 —— 纯 LangChain(子智能体即工具)")
    print("=" * 72)
    print("模型    : deepseek-chat")
    print(f"专员    : {' → '.join(name for name, _, _, _ in stages)}")
    print(f"主管    : {supervisor_cfg['name']}")
    print(f"工具    : {[t.name for t in tools]}")
    print("-" * 72)
    print("【岗位需求输入】")
    print(job_requirement)
    print("=" * 72)
    print()

    # ---- 6.3 运行 ----
    # recursion_limit:LangGraph 的「最大步数」保护。主管每轮要 1 次模型调用
    # 加 1 次工具节点,4 个专员加收尾约 10 步,默认的 25 够用;
    # 设成 50 是给主管"返工重派"留余量(它被允许发现产出不合格时重派一次)。
    config = {"recursion_limit": 50}

    # 图的输入格式固定是 {"messages": [...]},用户这句话就是第一条消息。
    payload = {"messages": [{"role": "user", "content": job_requirement}]}

    # 下面几个变量边跑边收集,跑完用来落盘:
    role_by_name = {name: cfg["role"] for name, cfg, _, _ in stages}  # 打印用
    order = [name for name, _, _, _ in stages]                        # 顺序
    stage_no = 0                                                      # 第几棒
    stage_outputs: dict[str, str] = {}                                # 各棒产出
    final_text = ""                                                    # 主管收尾发言

    # stream_mode="updates":每跑完一个节点就吐一块 {"节点名": 该节点产出的状态}。
    # 相比 invoke() 一次性等结果,这样能实时看到进展 —— 整个流程要跑好几分钟,
    # 没有进度输出的话用户会以为程序卡死了。
    #
    # 这个拓扑下只有主管一张图,4 个专员都在它的 tools 节点里执行,
    # 因此 chunk 的 key 基本只有模型节点和工具节点。
    # 我们不需要关心节点名,直接按**消息类型**区分就够了。
    for chunk in app.stream(payload, config=config, stream_mode="updates"):
        for _node, update in chunk.items():
            # update 是一个图状态字典,取它的 messages 增量。
            # 用 (update or {}) 兜底是因为有些节点可能不产出 messages 字段。
            for msg in (update or {}).get("messages") or []:

                # 情况 A:ToolMessage —— 某个专员干完活了
                if isinstance(msg, ToolMessage):
                    text = message_text(msg)
                    if not text.strip():
                        continue  # 空产出直接跳过,不占一棒
                    stage_no += 1
                    # msg.name 就是工具名,而工具名 = 专员名(前面特意这么设计的)
                    stage_outputs[msg.name] = text
                    print()
                    print(f"▶ 第 {stage_no} 棒 · {msg.name}({role_by_name.get(msg.name, '?')})"
                          f"  产出 {len(text)} 字")
                    print(f"  预览: {preview(text)}")
                    print("-" * 72)

                # 情况 B:AIMessage —— 模型说话了,分两种
                elif isinstance(msg, AIMessage):
                    text = message_text(msg)
                    if getattr(msg, "tool_calls", None):
                        # B1. 带 tool_calls:主管正在派活。
                        # tool_calls 是形如 [{"name": "jd_writer", "args": {...}}] 的列表;
                        # 通常只有一个,但模型偶尔会一次派多个,所以用 join 兜住。
                        # 这里打印的 text 是模型派活前的"过场话",仅供观察,
                        # 注意它可能是英文的 —— 模型准备调工具时习惯先用英文起话头。
                        targets = "、".join(tc["name"] for tc in msg.tool_calls)
                        print(f"主管决策: 派给 {targets} —— {preview(text, 80)}")
                    elif text.strip():
                        # B2. 不带 tool_calls:主管收尾了,这条就是它的总结陈词。
                        # 记录下来但**不作为终稿**(原因见下面)。
                        final_text = text

    # ---- 6.4 取终稿 ----

    # 主管最后那句只是概括性总结 —— 实测它会把三个平台的正文压缩成一句话,
    # 拿它当终稿会丢掉真正的内容(只剩 2.4 KB)。
    # 所以这里保持与 CrewAI 一致的语义:取最后一棒(platform_adapter)的完整产出。
    final_agent = order[-1]
    deliverable = stage_outputs.get(final_agent, "")

    print()
    print("=" * 72)
    print("【主管流程总结】")
    print("=" * 72)
    print(final_text)

    # ---- 6.5 落盘 ----
    # 每个专员一棒存一个文件,方便对照 CrewAI 里每个 Task 各自的 output。
    # mkdir(exist_ok=True):目录已存在时不报错。注意这里没加 parents=True,
    # 因为 outputs 的父目录 BASE_DIR 一定存在。
    outputs_dir = BASE_DIR / "outputs"
    outputs_dir.mkdir(exist_ok=True)
    for idx, name in enumerate(order, start=1):
        # :02d 把序号补成两位(01、02...),这样按文件名排序就是执行顺序,
        # 否则 10 会排在 2 前面。
        (outputs_dir / f"{idx:02d}_{name}.md").write_text(
            stage_outputs.get(name, ""), encoding="utf-8"
        )

    print()
    print("=" * 72)
    print(f"【最终成果:多平台 JD　　来自 {final_agent}】")
    print("=" * 72)
    print(deliverable)

    out_file = BASE_DIR / "output_multiplatform_jd.md"
    out_file.write_text(deliverable, encoding="utf-8")
    print()
    print(f"✅ 终稿已保存到:{out_file}")
    print(f"✅ 各阶段产出已保存到:{outputs_dir}")


# 只有直接运行这个文件时才执行 main()。

if __name__ == "__main__":
    main()
