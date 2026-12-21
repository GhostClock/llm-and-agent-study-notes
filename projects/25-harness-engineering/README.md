# 25. Harness Engineering 最小可用版（WatchX Pro 多语言营销文案）

对应课程：**拓展篇二《Harness Engineering 介绍与实践》（共 19 页）**，归属阶段：**L3 Agent 智能体**。

本项目为智能手表 **WatchX Pro** 自动生成美国（`us`）、日本（`japan`）、德国（`germany`）三市场的 `amazon` / `google` 营销文案并输出 JSON。工程原目录名为历史残留 `github_trend_reporter`，整理入库时已平铺重命名为 `25-harness-engineering`，并完成以下脱敏与清洗：

- 移除含真实密钥的 `.env`，新增占位符模板 [`.env.example`](./.env.example)；
- 将 [`requirements.txt`](./requirements.txt) 从 `UTF-16-LE` BOM 转换为标准 `UTF-8`（无 BOM）；
- 移除 `.idea/`、`.pytest_cache/`、`__pycache__/`、临时脚本 `tests1.py`、历史失败日志 `error_logs/failures.json`（保留 [`error_logs/.gitkeep`](./error_logs/.gitkeep)）；
- 移除旧时间戳输出副本，仅保留最新样例 [`campaign_20260422_203339.json`](./campaign_20260422_203339.json)。

## LangGraph Harness 闭环架构

```mermaid
flowchart TD
    Start(["开始"]) --> Plan["plan: 读取 AGENTS.md 与产品规格"]
    Plan --> Gen["generate: 生成三市场双平台 JSON 文案"]
    Gen --> Verify["verify: SEO 与文化合规校验"]
    Verify --> Decide{"should_repair<br/>存在 FAIL 且 retry_count < 2?"}
    Decide -- "是" --> Repair["repair: 修复文案（含简化提示二次解析兜底）"]
    Repair --> Verify
    Decide -- "否（通过或达上限）" --> Save["save: 写入 campaign_时间戳.json"]
    Save --> Test["test: 硬约束运行 pytest tests/"]
    Test --> TestDecide{"测试通过或达重试上限?"}
    TestDecide -- "失败且 test_retry_count < 2" --> RepairTest["repair_from_test: 按错误反馈修复"]
    RepairTest --> Test
    TestDecide -- "通过 / 达上限" --> EndNode(["END"])
    Handoff["handoff: ContextManager 交接文档（已注册未连边）"] -. "后续扩展" .-> Plan
```

> **核心三大支柱映射**：
> - **可读性**：[`AGENTS.md`](./AGENTS.md) 作为 AI 员工手册 + [`knowledge/`](./knowledge) 分层知识库（按需读取产品规格、SEO 与文化规范）；
> - **防御机制**：[`graph.py`](./graph.py) 以 `StateGraph` 锁定执行阶段与重试上限，[`test_node`](./graph.py) 通过 `subprocess` 强制执行 `pytest`；[`middleware.py`](./middleware.py) 提供回调式迭代熔断器 `IterationGuard`；
> - **反馈回路**：`verify → repair → verify` 合规修复回路、`test → repair_from_test → test` 测试反馈回路，以及 `record_failure` + `auto_improve_knowledge` 错误沉淀机制。

## 目录结构

| 路径 | 说明 |
| :--- | :--- |
| [`AGENTS.md`](./AGENTS.md) | 面向 Agent 的项目说明（`WHAT` / `HOW` / `RULES` / 持续改进） |
| [`run.py`](./run.py) | 主入口：构造初始 `CampaignState` 并调用 `build_graph().invoke(...)` |
| [`graph.py`](./graph.py) | 核心 Harness 编排：`CampaignState`、`ContextManager`、各阶段节点与双层闭环条件边 |
| [`agents.py`](./agents.py) | 独立单 Agent 最小原型（`create_agent` 对照实现，未被 `run.py` 直接调用） |
| [`middleware.py`](./middleware.py) | 回调护栏：`IterationGuard`（最大迭代熔断器）与 `LoggingCallback`（工具调用日志），可按需挂载到 `callbacks` |
| [`tools.py`](./tools.py) | 5 个 `@tool` 工具：读规格、读规则、存 JSON、SEO 校验、文化合规校验 |
| [`utils.py`](./utils.py) | 统一标准输出日志配置 `setup_logger` |
| [`knowledge/`](./knowledge) | 领域知识库：[`product_specs.md`](./knowledge/product_specs.md) · [`seo_guidelines.md`](./knowledge/seo_guidelines.md) · [`us_cultural_guide.md`](./knowledge/us_cultural_guide.md) |
| [`tests/test_campaign.py`](./tests/test_campaign.py) | `pytest` 硬约束测试：结构完整性、美国 SEO 合规、各市场 Amazon 文化合规 |
| [`campaign_20260422_203339.json`](./campaign_20260422_203339.json) | 最新 1 份样例输出（WatchX Pro 三市场双平台文案） |
| [`error_logs/.gitkeep`](./error_logs/.gitkeep) | 运行时失败日志目录占位（原历史 `failures.json` 已脱敏清理） |
| [`requirements.txt`](./requirements.txt) | Python 依赖清单（UTF-8 无 BOM） |
| [`.env.example`](./.env.example) | 环境变量模板（含 `DASHSCOPE_API_KEY` 与 `API_BASE_URL` 占位符） |

## 快速开始

```bash
# 1. 安装依赖（建议 Python 3.10+）
pip install -r requirements.txt

# 2. 配置环境变量
cp .env.example .env
# 编辑 .env 填入你的 DASHSCOPE_API_KEY
# 注意：run.py / graph.py 未自动调用 load_dotenv()，运行前请先导出环境变量
# Bash/Zsh:
export DASHSCOPE_API_KEY="your_dashscope_api_key_here"
# PowerShell:
# $env:DASHSCOPE_API_KEY="your_dashscope_api_key_here"

# 3. 运行 Harness 主流程
python run.py

# 4. 单独运行 pytest 硬约束测试（基于当前最新 campaign_*.json）
pytest tests/test_campaign.py -v
```

## 教学 Demo 已知边界说明（供学习对照）

为了保持与课程源码一致，以下实现细节未做改动，阅读或二开时可重点关注：

1. **`handoff_node` 未接入主流程边**：已在 [`graph.py`](./graph.py) 注册为节点，但留作后续扩展（见源码注释）。
2. **`auto_improve_knowledge` 路由细节**：`"日本市场禁止使用"` 当前误追加至 `knowledge/us_cultural_guide.md`，且 `"SEO关键词缺失"` 与 `verify_seo_compliance` 返回文本 `"缺少核心SEO关键词"` 未精确匹配。
3. **`test_node` 反馈捕获与重写**：`test_node` 将 `result.stderr` 作为 `test_feedback`（而 pytest 断言失败信息通常输出在 `stdout`），且 `repair_from_test_node` 修复 `state["campaigns"]` 后未再次调用 `save_node` 覆盖磁盘 JSON。
4. **`base_url` 固定在代码中**：`graph.py` 与 `agents.py` 直接传入 DashScope 兼容端点，如需切换至 OpenAI / DeepSeek，可结合 `API_BASE_URL` 与对应注释行调整。
