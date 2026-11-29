# 23. 多智能体招聘 JD 生产流水线（LangChain 1.x & AgentScope 2.x）

对应课程：**第 23 课《Multi-Agent 多智能体系统实战》**（P28 框架选型 & P29 多 Agent 实战：JD 生产标准流水线）。

四个专职智能体协作，将一句岗位需求加工为「需求分析 → JD 撰写 → SEO 优化 → 多平台适配（LinkedIn / Boss直聘 / 拉勾）」的完整招聘文案。同一套外置 YAML 配置提供 **LangChain 1.x** 与 **AgentScope 2.x** 两种实现。

## 架构拓扑：主管调度 + 专员工具化（Subagents-as-Tools）

```text
              ┌────────────────────┐
              │   supervisor       │  主管 Agent（持有 4 个专员工具）
              └─────────┬──────────┘
        ┌──────────┬────┴────┬───────────┐
   requirement_  jd_      seo_      platform_
     analyst     writer   optimizer   adapter
        └──────────┴────┬────┴───────────┘  ← 每个专员封装为工具
                        ▼                     返回各阶段标准化产出
```

- **LangChain 1.x 实现**（[`main.py`](./main.py)）：使用 `create_agent(name=...)` 构建 4 个专员子图并用 `@tool` 封装，由主管 `create_agent(tools=[...])` 调度，无需额外 `langgraph-supervisor` 依赖，通过 `stream_mode="updates"` 实时打印并落盘各棒产出。
- **AgentScope 2.x 实现**（[`agentscopesever.py`](./agentscopesever.py)）：使用 `agentscope.agent.Agent` 与 `FunctionTool`（显式配置 `PermissionBehavior.ALLOW`）包装异步 `delegate` 闭包，通过外部 `output_store` 字典边跑边收集各阶段产出与终稿。
- **配置外置**：所有角色人设与工作流顺序均外置在 [`config/agents.yaml`](./config/agents.yaml) 与 [`config/tasks.yaml`](./config/tasks.yaml) 中，改配置不改代码。

## 目录结构

| 路径 | 说明 |
| :--- | :--- |
| [`main.py`](./main.py) | LangChain 1.x 主入口：建专员 → `@tool` 包装 → 建主管 → 流式运行并落盘 |
| [`agentscopesever.py`](./agentscopesever.py) | AgentScope 2.x 对照实现：`FunctionTool` 包装异步专员 + `Toolkit` 主管调度 |
| [`config/agents.yaml`](./config/agents.yaml) | 主管 System Prompt 模板（`{workers}` / `{workflow}`）与 4 名专员 `role`/`goal`/`backstory` |
| [`config/tasks.yaml`](./config/tasks.yaml) | 4 阶段任务规范（`description` / `expected_output`），条目顺序即工作流派活顺序 |
| [`requirements.txt`](./requirements.txt) | 依赖清单（`langchain>=1.0`、`langchain-openai>=1.0`、`agentscope>=2.0`、`pyyaml`、`python-dotenv`） |
| [`.env.example`](./.env.example) | 环境变量模板（复制为 `.env` 并填入 `DEEPSEEK_API_KEY`） |
| [`outputs/`](./outputs) | 各阶段专员样例产出：[01 需求分析](./outputs/01_requirement_analyst.md) · [02 JD 草稿](./outputs/02_jd_writer.md) · [03 SEO 优化](./outputs/03_seo_optimizer.md) · [04 多平台适配](./outputs/04_platform_adapter.md) |
| [`output_multiplatform_jd.md`](./output_multiplatform_jd.md) | LangChain 1.x 运行生成的终稿样例（取最后一棒 `platform_adapter` 完整输出） |

## 快速开始

```bash
# 1. 安装依赖（推荐 Python 3.11+）
pip install -r requirements.txt

# 2. 配置环境变量
cp .env.example .env
# 编辑 .env，填入你的 DEEPSEEK_API_KEY

# 3. 运行 LangChain 1.x 主管调度流水线
python main.py

# 4. 或运行 AgentScope 2.x 对照实现
python agentscopesever.py
```

## 工程避坑要点

1. **终稿取自最后一棒专员，而非主管总结**：主管收尾发言只是概括性总结，会大幅压缩正文；两个入口均取最后一棒 `platform_adapter` 的完整产出落盘。
2. **工具名必须等于专员名**：LangChain 中依赖 `ToolMessage.name` 识别各阶段产出并落盘，保持与 `tasks.yaml` 中的 `agent` 字段一致。
3. **递归步数上限与权限放行**：LangChain 设置 `recursion_limit=50` 为返工重派留余量；AgentScope 2.x 为自定义 `FunctionTool` 显式配置 `PermissionBehavior.ALLOW` 避免运行时阻塞等待人工确认。
