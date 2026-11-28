# 07–09 · Naive RAG 构建流程与应用实践（全套代码与图解）

本目录统一归档 **L2 阶段第 7–9 课（Naive RAG 构建流程与应用实践）** 的全部可执行工程、示例文档、带详细注释版代码与零依赖 HTML 交互图解，完整覆盖「文档解析 → 文档分块 → 文本向量化 → Chroma 向量库 → 企业 HR 制度智能问答系统」端到端流水线。

## 目录索引

| 模块目录 | 对应课程环节 | 核心内容 |
| :--- | :--- | :--- |
| [`doc_parse_project/`](./doc_parse_project) | P10–P12 文档解析 | 四类文档解析示例（`txt_parse.py` · `docx_parse.py` · `pdf_parse.py` · `xlsx_parse.py`）、示例文档与解析输出 |
| [`chunk_project/`](./chunk_project) | P14–P15 文档分块 | 三档六法切分实现（定长 / 分隔符 / 递归 / 结构 / 语义 Ollama / 模型 LLM）与测试语料 |
| [`文档分块/`](./%E6%96%87%E6%A1%A3%E5%88%86%E5%9D%97) | P14–P15 分块图解 | `RAG文档分块方法详解.md`、分块方式交互图解 `01–05` 及 [`语义切分机制图解.html`](./%E6%96%87%E6%A1%A3%E5%88%86%E5%9D%97/%E8%AF%AD%E4%B9%89%E5%88%87%E5%88%86%E6%9C%BA%E5%88%B6%E5%9B%BE%E8%A7%A3.html) |
| [`文档向量/`](./%E6%96%87%E6%A1%A3%E5%90%91%E9%87%8F) | P17 向量原理 | [`文本是怎么变成向量的.html`](./%E6%96%87%E6%A1%A3%E5%90%91%E9%87%8F/%E6%96%87%E6%9C%AC%E6%98%AF%E6%80%8E%E4%B9%88%E5%8F%98%E6%88%90%E5%90%91%E9%87%8F%E7%9A%84.html)（嵌入模型与 2D 语义空间交互演示） |
| [`embedding_project/`](./embedding_project) | P21–P23 嵌入模型 | 云端百炼 API（`embedding_qwen.py`）与本地 Ollama `bge-m3`（`embedding_ollama.py`）调用示例 |
| [`chroma_project/`](./chroma_project) | P27–P29 向量数据库 | ChromaDB 持久化建库、入库与相似度检索演示（`chroma.py` · `ChromaDB使用1.py`） |
| [`naiverag_project/`](./naiverag_project) | P31 HR 制度问答实战 | 完整 Flask Web RAG 应用（文档上传解析、结构切分、Chroma 检索、多轮问答与本地会话持久化） |
| [`naiverag_project文档/`](./naiverag_project%E6%96%87%E6%A1%A3) | P31 实战说明文档 | [`应用实战：Naive RAG实现公司HR制度智能问答系统.md`](./naiverag_project%E6%96%87%E6%A1%A3/%E5%BA%94%E7%94%A8%E5%AE%9E%E6%88%98%EF%BC%9ANaive%20RAG%E5%AE%9E%E7%8E%B0%E5%85%AC%E5%8F%B8HR%E5%88%B6%E5%BA%A6%E6%99%BA%E8%83%BD%E9%97%AE%E7%AD%94%E7%B3%BB%E7%BB%9F.md) 与配图 |
| [`带详细注释的代码/`](./%E5%B8%A6%E8%AF%A6%E7%BB%86%E6%B3%A8%E9%87%8A%E7%9A%84%E4%BB%A3%E7%A0%81) | P31 逐行精读版 | 带完整中文逐行注释的核心源码与 [`EXECUTION_FLOW.md`](./%E5%B8%A6%E8%AF%A6%E7%BB%86%E6%B3%A8%E9%87%8A%E7%9A%84%E4%BB%A3%E7%A0%81/EXECUTION_FLOW.md) 执行链路说明 |

## 快速开始

1. 复制环境变量模板并填入密钥：
   ```bash
   cp .env.example .env
   ```
   - `DASHSCOPE_API_KEY`：阿里云百炼 API Key（必填，用于 Qwen 嵌入与对话模型）
   - `OPENAI_API_KEY`：OpenAI API Key（可选）
   - `OLLAMA_HOST`：本地 Ollama 地址（可选，默认 `http://localhost:11434`，使用本地向量模型前需先运行 `ollama pull bge-m3`）
2. 进入对应子工程目录安装依赖（如 `pip install -r requirements.txt`）并运行示例脚本；HTML 交互图解可直接用浏览器打开。
