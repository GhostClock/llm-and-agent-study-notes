# 06 · 如何利用 AI 工具辅助编程（配套实战代码）

本目录归档 **L1 阶段第 6 课（如何利用 AI 工具辅助编程）** 的配套实战工程，包含「企业运营成本分析核算（Gradio + 多线程 LLM 流水线）」与「数据库多表联合查询 Text2SQL（Streamlit + Few-Shot 提示工程）」两个完整案例，适合作为 WorkBuddy / 通义灵码（Qoder CN）代码生成、解析优化与 PyCharm Debug 调试的实战练习工程。

## 目录索引

| 模块 / 文件 | 核心内容 | 对应运行方式 |
| :--- | :--- | :--- |
| [`requirements.txt`](./requirements.txt) | 项目 Python 依赖清单（已转为标准 UTF-8 编码） | `pip install -r requirements.txt` |
| [`.env.example`](./.env.example) | 环境变量配置模板（仅占位符，无真实密钥） | 复制为 `.env` 或导出环境变量 |
| [`实战案例代码/cost_analysis/`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/cost_analysis) | **案例一：企业运营成本分析核算** — 基于 Gradio 与多线程 `CostAnalysisPipeline` 的财报五步分析与竞品对标系统（[`cost_analysis.py`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/cost_analysis/cost_analysis.py)） | `cd 实战案例代码/cost_analysis && python cost_analysis.py` |
| [`实战案例代码/cost_analysis/data/`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/cost_analysis/data) | 上市公司财报输入样本（[`三一重工.json`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/cost_analysis/data/%E4%B8%89%E4%B8%80%E9%87%8D%E5%B7%A5.json) · [`中联重科.json`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/cost_analysis/data/%E4%B8%AD%E8%81%94%E9%87%8D%E7%A7%91.json)）及东方财富数据采集脚本（[`三一重工.py`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/cost_analysis/data/%E4%B8%89%E4%B8%80%E9%87%8D%E5%B7%A5.py) · [`中联重科.py`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/cost_analysis/data/%E4%B8%AD%E8%81%94%E9%87%8D%E7%A7%91.py)，已脱敏移除个人 Cookie） | 可选重新采集，直接复用现成 JSON 即可 |
| [`实战案例代码/cost_analysis/result/`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/cost_analysis/result) | 报告输出目录，内置 [`version1/`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/cost_analysis/result/version1) 与 [`version2/`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/cost_analysis/result/version2) 两版完整企业单评与对标分析报告样例 | 运行 `cost_analysis.py` 后自动写入该目录 |
| [`实战案例代码/db_query/`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/db_query) | **案例二：数据库多表联合查询 Text2SQL** — 基于 Streamlit 与 Few-Shot 提示词的多表 SQL 生成应用（[`db_query.py`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/db_query/db_query.py)）及 MySQL `world` 示例表结构（[`world.sql`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/db_query/world.sql) · [`world_full.sql`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/db_query/world_full.sql)） | `cd 实战案例代码/db_query && streamlit run db_query.py` |

## 快速开始

### 1. 安装依赖

建议在独立的 Python 虚拟环境中安装：

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
```

### 2. 配置环境变量

两个案例均通过阿里云百炼 DashScope 的 OpenAI 兼容接口调用 Qwen 模型，运行前需设置环境变量 `DASHSCOPE_API_KEY`（参考 [`.env.example`](./.env.example)）：

```bash
# macOS / Linux
export DASHSCOPE_API_KEY="your_dashscope_api_key_here"
```

```powershell
# Windows PowerShell
$env:DASHSCOPE_API_KEY="your_dashscope_api_key_here"
```

### 3. 运行案例

#### 案例一：企业运营成本分析核算（Gradio）

```bash
cd 实战案例代码/cost_analysis
python cost_analysis.py
```

- 启动后在浏览器访问 `http://127.0.0.1:8080`（源码 `main()` 默认绑定 `server_port=8080`）。
- 将 [`data/三一重工.json`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/cost_analysis/data/%E4%B8%89%E4%B8%80%E9%87%8D%E5%B7%A5.json) 与 [`data/中联重科.json`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/cost_analysis/data/%E4%B8%AD%E8%81%94%E9%87%8D%E7%A7%91.json) 中的财报文本分别填入两个输入框，点击「生成并比较报告」。
- 程序会通过多线程并行执行两家企业的「指标提取 → 指标分析 → 趋势预测 → 成本优化 → 报告整合」流水线，随后生成对标报告并保存至 `result/` 目录（注意：单次完整分析涉及多轮大模型调用，Token 消耗较高，请结合模型配额合理选用）。

#### 案例二：数据库多表联合查询 Text2SQL（Streamlit）

```bash
cd 实战案例代码/db_query
streamlit run db_query.py
```

- 启动后在浏览器访问 `http://localhost:8501`。
- 可通过页面上的「表结构数量」控件设置多张表，将 [`world.sql`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/db_query/world.sql) 中的 `city`、`country`、`countrylanguage` 建表 DDL 分别粘贴到输入框，输入自然语言查询需求后点击「提交」即可生成对应的联合查询 SQL；如需在本地 MySQL 实测执行结果，可导入 [`world_full.sql`](./%E5%AE%9E%E6%88%98%E6%A1%88%E4%BE%8B%E4%BB%A3%E7%A0%81/db_query/world_full.sql)。
