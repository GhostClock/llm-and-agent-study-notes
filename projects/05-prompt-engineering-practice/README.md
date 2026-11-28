# 05 · 提示工程特训与实战（配套代码与资料）

本目录归档 **L1 阶段第 5 课（`L1_day04` 提示工程特训与实战）** 的全部配套代码、提示词模板、业务知识库、测试数据与扩展安全资料，覆盖「乔哈里视窗提示策略 → DeepSeek / Qwen API 调用 → 电商销售数据分析助手（Coze）→ 连锁奶茶店 Prompt 四版工程化迭代」。

## 目录索引

| 模块 / 文件 | 对应课程环节 | 核心内容 |
| :--- | :--- | :--- |
| [`提示词领域的乔哈里视窗.md`](./%E6%8F%90%E7%A4%BA%E8%AF%8D%E9%A2%86%E5%9F%9F%E7%9A%84%E4%B9%94%E5%93%88%E9%87%8C%E8%A7%86%E7%AA%97.md) | P05 乔哈里视窗 | 四象限人机知识边界与对应提示词写作策略详解 |
| [`大语言模型提示注入攻击安全.pdf`](./%E5%A4%A7%E8%AF%AD%E8%A8%80%E6%A8%A1%E5%9E%8B%E6%8F%90%E7%A4%BA%E6%B3%A8%E5%85%A5%E6%94%BB%E5%87%BB%E5%AE%89%E5%85%A8.pdf) | 提示词安全扩展 | 大语言模型提示注入攻击原理与防护参考资料 |
| [`大模型应用开发/LLM_Project/`](./%E5%A4%A7%E6%A8%A1%E5%9E%8B%E5%BA%94%E7%94%A8%E5%BC%80%E5%8F%91/LLM_Project) | P11–P12 API 基础调用 | OpenAI SDK 调用 DeepSeek（[`deepseek.py`](./%E5%A4%A7%E6%A8%A1%E5%9E%8B%E5%BA%94%E7%94%A8%E5%BC%80%E5%8F%91/LLM_Project/deepseek.py)）与通义千问（[`hello_qwen.py`](./%E5%A4%A7%E6%A8%A1%E5%9E%8B%E5%BA%94%E7%94%A8%E5%BC%80%E5%8F%91/LLM_Project/hello_qwen.py)）基础示例 |
| [`大模型应用开发/LLM_Project2/`](./%E5%A4%A7%E6%A8%A1%E5%9E%8B%E5%BA%94%E7%94%A8%E5%BC%80%E5%8F%91/LLM_Project2) | P11–P12 API 进阶调用 | 带角色设定与多模型对比的 [`hello_deepseek.py`](./%E5%A4%A7%E6%A8%A1%E5%9E%8B%E5%BA%94%E7%94%A8%E5%BC%80%E5%8F%91/LLM_Project2/hello_deepseek.py) 与 [`hello_qwen.py`](./%E5%A4%A7%E6%A8%A1%E5%9E%8B%E5%BA%94%E7%94%A8%E5%BC%80%E5%8F%91/LLM_Project2/hello_qwen.py) |
| [`电商销售数据分析助手/`](./%E7%94%B5%E5%95%86%E9%94%80%E5%94%AE%E6%95%B0%E6%8D%AE%E5%88%86%E6%9E%90%E5%8A%A9%E6%89%8B) | P14 Coze 项目实战 | Coze 单 Agent 完整系统提示词（[`电商销售数据分析提示词模版.md`](./%E7%94%B5%E5%95%86%E9%94%80%E5%94%AE%E6%95%B0%E6%8D%AE%E5%88%86%E6%9E%90%E5%8A%A9%E6%89%8B/%E7%94%B5%E5%95%86%E9%94%80%E5%94%AE%E6%95%B0%E6%8D%AE%E5%88%86%E6%9E%90%E6%8F%90%E7%A4%BA%E8%AF%8D%E6%A8%A1%E7%89%88.md)）与 [`电商销售数据.xlsx`](./%E7%94%B5%E5%95%86%E9%94%80%E5%94%AE%E6%95%B0%E6%8D%AE%E5%88%86%E6%9E%90%E5%8A%A9%E6%89%8B/%E7%94%B5%E5%95%86%E9%94%80%E5%94%AE%E6%95%B0%E6%8D%AE.xlsx) |
| [`连锁奶茶店_Prompt项目/Prompt_project/`](./%E8%BF%9E%E9%94%81%E5%A5%B6%E8%8C%B6%E5%BA%97_Prompt%E9%A1%B9%E7%9B%AE/Prompt_project) | P15 Python Prompt 工程 | 四版提示词迭代主工程：[`code/models.py`](./%E8%BF%9E%E9%94%81%E5%A5%B6%E8%8C%B6%E5%BA%97_Prompt%E9%A1%B9%E7%9B%AE/Prompt_project/code/models.py)、[`prompt1.py`](./%E8%BF%9E%E9%94%81%E5%A5%B6%E8%8C%B6%E5%BA%97_Prompt%E9%A1%B9%E7%9B%AE/Prompt_project/code/prompt1.py)–[`prompt4.py`](./%E8%BF%9E%E9%94%81%E5%A5%B6%E8%8C%B6%E5%BA%97_Prompt%E9%A1%B9%E7%9B%AE/Prompt_project/code/prompt4.py)、5 份业务知识库（[`docs/`](./%E8%BF%9E%E9%94%81%E5%A5%B6%E8%8C%B6%E5%BA%97_Prompt%E9%A1%B9%E7%9B%AE/Prompt_project/docs)）与 V1–V4 提示词模板（[`prompt/`](./%E8%BF%9E%E9%94%81%E5%A5%B6%E8%8C%B6%E5%BA%97_Prompt%E9%A1%B9%E7%9B%AE/Prompt_project/prompt)） |
| [`连锁奶茶店_Prompt项目/Promt_project2/`](./%E8%BF%9E%E9%94%81%E5%A5%B6%E8%8C%B6%E5%BA%97_Prompt%E9%A1%B9%E7%9B%AE/Promt_project2) | P15 二次运行对照 | 同套代码结构的独立复现运行副本与生成结果 |
| [`连锁奶茶店_Prompt项目/项目产品需求.md`](./%E8%BF%9E%E9%94%81%E5%A5%B6%E8%8C%B6%E5%BA%97_Prompt%E9%A1%B9%E7%9B%AE/%E9%A1%B9%E7%9B%AE%E4%BA%A7%E5%93%81%E9%9C%80%E6%B1%82.md) | P15 业务需求 | 连锁奶茶店营销创意生成（产品名 / 海报广告语 / 产品描述）需求说明 |
| [`连锁奶茶店_Prompt项目/项目运行结果说明/`](./%E8%BF%9E%E9%94%81%E5%A5%B6%E8%8C%B6%E5%BA%97_Prompt%E9%A1%B9%E7%9B%AE/%E9%A1%B9%E7%9B%AE%E8%BF%90%E8%A1%8C%E7%BB%93%E6%9E%9C%E8%AF%B4%E6%98%8E) | P15 迭代对比复盘 | [`奶茶Prompt项目说明-迭代对比报告.pdf`](./%E8%BF%9E%E9%94%81%E5%A5%B6%E8%8C%B6%E5%BA%97_Prompt%E9%A1%B9%E7%9B%AE/%E9%A1%B9%E7%9B%AE%E8%BF%90%E8%A1%8C%E7%BB%93%E6%9E%9C%E8%AF%B4%E6%98%8E/%E5%A5%B6%E8%8C%B6Prompt%E9%A1%B9%E7%9B%AE%E8%AF%B4%E6%98%8E-%E8%BF%AD%E4%BB%A3%E5%AF%B9%E6%AF%94%E6%8A%A5%E5%91%8A.pdf) 及 3 轮完整运行日志（[`runs/`](./%E8%BF%9E%E9%94%81%E5%A5%B6%E8%8C%B6%E5%BA%97_Prompt%E9%A1%B9%E7%9B%AE/%E9%A1%B9%E7%9B%AE%E8%BF%90%E8%A1%8C%E7%BB%93%E6%9E%9C%E8%AF%B4%E6%98%8E/runs)） |

## 快速开始

### 1. 配置环境变量

参考 [`.env.example`](./.env.example) 在系统环境变量中配置对应 API Key（或在终端临时导出）：

- `DASHSCOPE_API_KEY`：阿里云百炼 API Key（用于 Qwen 示例与连锁奶茶店 Prompt 项目）
- `DEEPSEEK_API_KEY`：DeepSeek API Key（用于 DeepSeek API 调用示例）

> 说明：`LLM_Project/hello_qwen.py` 与 `LLM_Project2/hello_qwen.py` 中的 `base_url` 为课程演示用的百炼地域接入地址，如使用通用百炼兼容接口，可改为 `https://dashscope.aliyuncs.com/compatible-mode/v1`（与 `Prompt_project/code/models.py` 一致）。

### 2. 安装依赖

```bash
# 基础 API 调用仅需 OpenAI SDK
pip install openai

# 或进入连锁奶茶店项目目录安装固定依赖
cd 连锁奶茶店_Prompt项目/Prompt_project
pip install -r requirements.txt
```

### 3. 运行示例

```bash
# 1) 运行 DeepSeek / Qwen 基础调用
python 大模型应用开发/LLM_Project/deepseek.py
python 大模型应用开发/LLM_Project/hello_qwen.py

# 2) 按版本顺序运行连锁奶茶店 Prompt 工程（V1 → V4）
cd 连锁奶茶店_Prompt项目/Prompt_project/code
python prompt1.py
python prompt2.py
python prompt3.py
python prompt4.py
```
