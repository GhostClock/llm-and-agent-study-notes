# 24. LangGraph V1.x 专题课全套代码（通识篇 · 深入篇 · 实战篇）

对应课程：**第 24 课《LangGraph 专题课》（主讲人：Cat，`LangGraph专题课-V2.pptx`，共 58 页）**，归属阶段：**L3 Agent 智能体**。

所有项目均已完成安全脱敏与轻量化清理（移除 `.env` 真实密钥、`.venv`、`.idea`、`.git`、`imgs/` 等冗余文件），保留全部可运行源码与依赖配置。

## 三大模块结构

| 目录 | 对应篇章 | 说明 |
| :--- | :--- | :--- |
| [`LangGraphV1.x/`](./LangGraphV1.x) | **通识篇（P01–P40）& 深入篇（P41–P56）** | 60+ 个分主题精讲 Python 脚本，覆盖 `base/`、`adv/`、`persistence/`、`toolUse/`、`multi-agent/` 五大子目录 |
| [`hitl_demo/`](./hitl_demo) | **通识篇 P36 实战** | 具备人机交互（HITL）能力的智能助手（FastAPI + LangGraph `interrupt_before` + React 前端，见 [`hitl_demo/README.md`](./hitl_demo/README.md)） |
| [`travel_planner/`](./travel_planner) | **实战篇（P57–P58）** | 基于 LangGraph 的旅游规划智能体（`StateGraph` + `ToolNode` + 6 大旅游/地图工具 + Gradio，见 [`travel_planner/README.md`](./travel_planner/README.md)） |

## 快速开始

```bash
# 1. 创建 Python 3.11 虚拟环境并安装核心依赖
pip install -r requirements.txt
# 提示：若 Windows 安装 pygraphviz 报错，可注释 requirements.txt 中 pygraphviz 一行

# 2. 按子项目配置环境变量
cp LangGraphV1.x/.env.example LangGraphV1.x/.env
cp hitl_demo/backend/.env.example hitl_demo/backend/.env
cp travel_planner/.env.example travel_planner/.env
# 分别填入你的 DEEPSEEK_API_KEY / DASHSCOPE_API_KEY / AMAP_API_KEY
```

## 教学脚本索引（`LangGraphV1.x/`）

### 一、通识篇 · 基础术语（[`LangGraphV1.x/base/`](./LangGraphV1.x/base)）
- 图入门与编译：[`BaseGraph.py`](./LangGraphV1.x/base/BaseGraph.py) · [`llm_nodes.py`](./LangGraphV1.x/base/llm_nodes.py) · [`初识Graph.py`](./LangGraphV1.x/base/%E5%88%9D%E8%AF%86Graph.py) · [`初识Graph2.py`](./LangGraphV1.x/base/%E5%88%9D%E8%AF%86Graph2.py) · [`深入Graph.py`](./LangGraphV1.x/base/%E6%B7%B1%E5%85%A5Graph.py) · [`步骤序列.py`](./LangGraphV1.x/base/%E6%AD%A5%E9%AA%A4%E5%BA%8F%E5%88%97.py) · [`条件边.py`](./LangGraphV1.x/base/%E6%9D%A1%E4%BB%B6%E8%BE%B9.py)
- Schema 与多模式（P21）：[`Schema.py`](./LangGraphV1.x/base/Schema.py) · [`Multiple_schemas_a.py`](./LangGraphV1.x/base/Multiple_schemas_a.py) · [`Multiple_schemas_b.py`](./LangGraphV1.x/base/Multiple_schemas_b.py)
- Reducers 与消息归约（P22–P23）：[`Reducers.py`](./LangGraphV1.x/base/Reducers.py) · [`Messages_std.py`](./LangGraphV1.x/base/Messages_std.py) · [`Messages_Reducer.py`](./LangGraphV1.x/base/Messages_Reducer.py) · [`Messages_Customize_Reducer.py`](./LangGraphV1.x/base/Messages_Customize_Reducer.py)

### 二、通识篇 · 高级特性与控制流（[`LangGraphV1.x/adv/`](./LangGraphV1.x/adv)）
- 可视化（P26）：[`Visualization.py`](./LangGraphV1.x/adv/Visualization.py)
- Send 与 Map-Reduce 并行（P27–P28）：[`Map-reduce.py`](./LangGraphV1.x/adv/Map-reduce.py) · [`Map-reduce2.py`](./LangGraphV1.x/adv/Map-reduce2.py) · [`示例4_如何创建用于并行执行的MapReduce分支.py`](./LangGraphV1.x/adv/%E7%A4%BA%E4%BE%8B4_%E5%A6%82%E4%BD%95%E5%88%9B%E5%BB%BA%E7%94%A8%E4%BA%8E%E5%B9%B6%E8%A1%8C%E6%89%A7%E8%A1%8C%E7%9A%84MapReduce%E5%88%86%E6%94%AF.py)
- 并行扇出扇入与条件分支（P29）：[`示例3.1_如何并行运行图节点.py`](./LangGraphV1.x/adv/%E7%A4%BA%E4%BE%8B3.1_%E5%A6%82%E4%BD%95%E5%B9%B6%E8%A1%8C%E8%BF%90%E8%A1%8C%E5%9B%BE%E8%8A%82%E7%82%B9.py) · [`示例3.2_带额外步骤的并行节点扇出和扇入.py`](./LangGraphV1.x/adv/%E7%A4%BA%E4%BE%8B3.2_%E5%B8%A6%E9%A2%9D%E5%A4%96%E6%AD%A5%E9%AA%A4%E7%9A%84%E5%B9%B6%E8%A1%8C%E8%8A%82%E7%82%B9%E6%89%87%E5%87%BA%E5%92%8C%E6%89%87%E5%85%A5.py) · [`示例3.3_条件分支.py`](./LangGraphV1.x/adv/%E7%A4%BA%E4%BE%8B3.3_%E6%9D%A1%E4%BB%B6%E5%88%86%E6%94%AF.py)
- Command / Checkpoints / Configuration（P30–P33）：[`Command.py`](./LangGraphV1.x/adv/Command.py) · [`Checkpoints.py`](./LangGraphV1.x/adv/Checkpoints.py) · [`Configuration.py`](./LangGraphV1.x/adv/Configuration.py)
- Interrupt 与人机交互（P34–P35）：[`interrupt_demo.py`](./LangGraphV1.x/adv/interr/interrupt_demo.py) · [`interrrput_demo2.py`](./LangGraphV1.x/adv/interr/interrrput_demo2.py) · [`interrupt_hitl.py`](./LangGraphV1.x/adv/interr/interrupt_hitl.py) · [`如何编辑图状态.py`](./LangGraphV1.x/adv/interr/%E5%A6%82%E4%BD%95%E7%BC%96%E8%BE%91%E5%9B%BE%E7%8A%B6%E6%80%81.py) · [`agent中使用interrup.py`](./LangGraphV1.x/adv/interr/agent%E4%B8%AD%E4%BD%BF%E7%94%A8interrup.py) · [`审查工具使用.py`](./LangGraphV1.x/adv/interr/%E5%AE%A1%E6%9F%A5%E5%B7%A5%E5%85%B7%E4%BD%BF%E7%94%A8.py)
- Subgraphs 子图（P37–P38）：[`Subgraphs.py`](./LangGraphV1.x/adv/subgraphs/Subgraphs.py) · [`示例7_如何将控制流和状态更新与命令结合.py`](./LangGraphV1.x/adv/subgraphs/%E7%A4%BA%E4%BE%8B7_%E5%A6%82%E4%BD%95%E5%B0%86%E6%8E%A7%E5%88%B6%E6%B5%81%E5%92%8C%E7%8A%B6%E6%80%81%E6%9B%B4%E6%96%B0%E4%B8%8E%E5%91%BD%E4%BB%A4%E7%BB%93%E5%90%88.py)
- ToolNode 与递归循环控制（P39–P40）：[`ToolNode.py`](./LangGraphV1.x/adv/ToolNode.py) · [`示例5.1_设置递归限制.py`](./LangGraphV1.x/adv/loop/%E7%A4%BA%E4%BE%8B5.1_%E8%AE%BE%E7%BD%AE%E9%80%92%E5%BD%92%E9%99%90%E5%88%B6.py) · [`示例5.3_如何在达到递归限制前返回状态.py`](./LangGraphV1.x/adv/loop/%E7%A4%BA%E4%BE%8B5.3_%E5%A6%82%E4%BD%95%E5%9C%A8%E8%BE%BE%E5%88%B0%E9%80%92%E5%BD%92%E9%99%90%E5%88%B6%E5%89%8D%E8%BF%94%E5%9B%9E%E7%8A%B6%E6%80%81.py)

### 三、深入篇 · 持久化、工具控制与多智能体
- 持久化与会话历史（[`LangGraphV1.x/persistence/`](./LangGraphV1.x/persistence)，P44–P47）：[`示例11_如何为图添加线程级持久性.py`](./LangGraphV1.x/persistence/%E7%A4%BA%E4%BE%8B11_%E5%A6%82%E4%BD%95%E4%B8%BA%E5%9B%BE%E6%B7%BB%E5%8A%A0%E7%BA%BF%E7%A8%8B%E7%BA%A7%E6%8C%81%E4%B9%85%E6%80%A7.py) · [`示例12_如何为子图添加线程级持久性.py`](./LangGraphV1.x/persistence/%E7%A4%BA%E4%BE%8B12_%E5%A6%82%E4%BD%95%E4%B8%BA%E5%AD%90%E5%9B%BE%E6%B7%BB%E5%8A%A0%E7%BA%BF%E7%A8%8B%E7%BA%A7%E6%8C%81%E4%B9%85%E6%80%A7.py) · [`示例13_如何为图添加跨线程级持久性.py`](./LangGraphV1.x/persistence/%E7%A4%BA%E4%BE%8B13_%E5%A6%82%E4%BD%95%E4%B8%BA%E5%9B%BE%E6%B7%BB%E5%8A%A0%E8%B7%A8%E7%BA%BF%E7%A8%8B%E7%BA%A7%E6%8C%81%E4%B9%85%E6%80%A7.py) · [`示例14_如何使用Redis检查点.py`](./LangGraphV1.x/persistence/%E7%A4%BA%E4%BE%8B14_%E5%A6%82%E4%BD%95%E4%BD%BF%E7%94%A8Redis%E6%A3%80%E6%9F%A5%E7%82%B9.py) · [`示例14_如何创建自定义检查点.py`](./LangGraphV1.x/persistence/%E7%A4%BA%E4%BE%8B14_%E5%A6%82%E4%BD%95%E5%88%9B%E5%BB%BA%E8%87%AA%E5%AE%9A%E4%B9%89%E6%A3%80%E6%9F%A5%E7%82%B9.py) · [`示例15_如何使用MongoDB检查点.py`](./LangGraphV1.x/persistence/%E7%A4%BA%E4%BE%8B15_%E5%A6%82%E4%BD%95%E4%BD%BF%E7%94%A8MongoDB%E6%A3%80%E6%9F%A5%E7%82%B9.py) · [`简单Agent聊天消息管理.py`](./LangGraphV1.x/persistence/%E7%AE%80%E5%8D%95Agent%E8%81%8A%E5%A4%A9%E6%B6%88%E6%81%AF%E7%AE%A1%E7%90%86.py) · [`通过函数修剪消息.py`](./LangGraphV1.x/persistence/%E9%80%9A%E8%BF%87%E5%87%BD%E6%95%B0%E4%BF%AE%E5%89%AA%E6%B6%88%E6%81%AF.py) · [`RemoveMessage删除消息.py`](./LangGraphV1.x/persistence/RemoveMessage%E5%88%A0%E9%99%A4%E6%B6%88%E6%81%AF.py) · [`删除消息节点.py`](./LangGraphV1.x/persistence/%E5%88%A0%E9%99%A4%E6%B6%88%E6%81%AF%E8%8A%82%E7%82%B9.py) · [`如何添加会话历史摘要.py`](./LangGraphV1.x/persistence/%E5%A6%82%E4%BD%95%E6%B7%BB%E5%8A%A0%E4%BC%9A%E8%AF%9D%E5%8E%86%E5%8F%B2%E6%91%98%E8%A6%81.py)
- 控制工具调用与节点重试（[`LangGraphV1.x/toolUse/`](./LangGraphV1.x/toolUse)，P49–P53）：[`模型调用.py`](./LangGraphV1.x/toolUse/%E6%A8%A1%E5%9E%8B%E8%B0%83%E7%94%A8.py) · [`LangGraph_ToolNode.py`](./LangGraphV1.x/toolUse/LangGraph_ToolNode.py) · [`异常ToolNode.py`](./LangGraphV1.x/toolUse/%E5%BC%82%E5%B8%B8ToolNode.py) · [`自定义策略.py`](./LangGraphV1.x/toolUse/%E8%87%AA%E5%AE%9A%E4%B9%89%E7%AD%96%E7%95%A5.py) · [`如何将图状态传递给工具.py`](./LangGraphV1.x/toolUse/%E5%A6%82%E4%BD%95%E5%B0%86%E5%9B%BE%E7%8A%B6%E6%80%81%E4%BC%A0%E9%80%92%E7%BB%99%E5%B7%A5%E5%85%B7.py) · [`传递共享存储.py`](./LangGraphV1.x/toolUse/%E4%BC%A0%E9%80%92%E5%85%B1%E4%BA%AB%E5%AD%98%E5%82%A8.py) · [`如何传递配置给工具.py`](./LangGraphV1.x/toolUse/%E5%A6%82%E4%BD%95%E4%BC%A0%E9%80%92%E9%85%8D%E7%BD%AE%E7%BB%99%E5%B7%A5%E5%85%B7.py) · [`如何从工具更新图状态.py`](./LangGraphV1.x/toolUse/%E5%A6%82%E4%BD%95%E4%BB%8E%E5%B7%A5%E5%85%B7%E6%9B%B4%E6%96%B0%E5%9B%BE%E7%8A%B6%E6%80%81.py) · [`如何处理大量工具.py`](./LangGraphV1.x/toolUse/%E5%A6%82%E4%BD%95%E5%A4%84%E7%90%86%E5%A4%A7%E9%87%8F%E5%B7%A5%E5%85%B7.py) · [`示例9_如何添加节点重试策略.py`](./LangGraphV1.x/toolUse/%E7%A4%BA%E4%BE%8B9_%E5%A6%82%E4%BD%95%E6%B7%BB%E5%8A%A0%E8%8A%82%E7%82%B9%E9%87%8D%E8%AF%95%E7%AD%96%E7%95%A5.py)
- 多智能体（[`LangGraphV1.x/multi-agent/`](./LangGraphV1.x/multi-agent)，P55–P56）：[`使用Command进行交接.py`](./LangGraphV1.x/multi-agent/%E4%BD%BF%E7%94%A8Command%E8%BF%9B%E8%A1%8C%E4%BA%A4%E6%8E%A5.py) · [`使用工具实现交接.py`](./LangGraphV1.x/multi-agent/%E4%BD%BF%E7%94%A8%E5%B7%A5%E5%85%B7%E5%AE%9E%E7%8E%B0%E4%BA%A4%E6%8E%A5.py) · [`如何构建多智能体网络.py`](./LangGraphV1.x/multi-agent/%E5%A6%82%E4%BD%95%E6%9E%84%E5%BB%BA%E5%A4%9A%E6%99%BA%E8%83%BD%E4%BD%93%E7%BD%91%E7%BB%9C.py) · [`如何在多智能体网络添加多轮对话.py`](./LangGraphV1.x/multi-agent/%E5%A6%82%E4%BD%95%E5%9C%A8%E5%A4%9A%E6%99%BA%E8%83%BD%E4%BD%93%E7%BD%91%E7%BB%9C%E6%B7%BB%E5%8A%A0%E5%A4%9A%E8%BD%AE%E5%AF%B9%E8%AF%9D.py)
