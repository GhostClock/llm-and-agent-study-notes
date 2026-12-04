# 基于 LangGraph 的旅游规划机器人（`travel_planner`）

对应课程：**第 24 课《LangGraph 专题课》实战篇（P57–P58）**。

本项目基于 **LangGraph `StateGraph` + `ToolNode` + `InMemorySaver` + Gradio** 构建智能旅游规划助手，支持目的地推荐、景点抓取、路线交通规划、周边餐饮/酒店 POI 查询与对话信息保存。

## 工作流架构（Mermaid）

```mermaid
flowchart LR
    U["用户输入 (Gradio Web UI)"] --> START((START))
    START --> AG["agent 节点\nAsyncAgent + 提示词模板"]
    AG --> COND{"tools_condition\n是否触发工具调用?"}
    COND -->|"是 (tool_calls)"| TN["tools 节点 (ToolNode)\n6 大旅游规划工具"]
    TN -->|"ToolMessage 回传"| AG
    COND -->|"否 (最终回答)"| END((END))
    MEM[("InMemorySaver\n线程级记忆检查点")] -.-> AG
```

## 目录结构

| 路径 | 说明 |
| :--- | :--- |
| [`webrun.py`](./webrun.py) | Gradio Web 启动入口（异步调用 `init_app`，管理对话与 `thread_id`） |
| [`graph/graph.py`](./graph/graph.py) | 状态图构建 `create_graph()` 与带 `InMemorySaver` 编译入口 `init_app()` |
| [`agents/agents.py`](./agents/agents.py) | `Agent` / `AsyncAgent` / `SyncAgent` 封装（绑定 Prompt 模板与工具列表） |
| [`models/factory.py`](./models/factory.py) | `LLMFactory` 大模型工厂（基于 `DASHSCOPE_API_KEY` / `DASHSCOPE_URL`） |
| [`states/state.py`](./states/state.py) | 图共享状态 `PublicState`（含 `add_messages` 归约器） |
| [`prompts/main.py`](./prompts/main.py) | 旅游规划助手系统提示词模板 `agent_prompt_template` |
| [`tools/`](./tools) | 6 个业务工具 + 静态地图工具：[`attractions.py`](./tools/attractions.py) · [`locations.py`](./tools/locations.py) · [`nearby.py`](./tools/nearby.py) · [`transportation.py`](./tools/transportation.py) · [`web_search.py`](./tools/web_search.py) · [`save.py`](./tools/save.py) · [`static_map.py`](./tools/static_map.py) |
| [`utils/helper.py`](./utils/helper.py) | 本地时间、`thread_id` 生成与聊天记录保存工具 |
| [`req.txt`](./req.txt) | 项目依赖列表 |
| [`.env.example`](./.env.example) | 环境变量模板 |

## 快速启动

```bash
# 1. 安装依赖（推荐 Python 3.11）
pip install -r req.txt

# 2. 配置环境变量
cp .env.example .env
# 填入 DASHSCOPE_API_KEY 与 AMAP_API_KEY（高德地图 Web 服务 Key）

# 3. 启动 Gradio Web 界面
python webrun.py
```
