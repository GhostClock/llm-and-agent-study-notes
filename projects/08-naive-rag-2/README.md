# 08 · Naive RAG 构建流程与应用实践（2）—— 独有交互图解

本目录归档 L2-day02（第 8 课）`8.NaiveRAG构建流程与应用实践-2-代码` 中**独有、未出现在 `projects/09-naive-rag` 的交互式教学图解页面**。

## 去重说明（与 `projects/09-naive-rag` 的关系）

第 8 课与第 9 课共用同一份 32 页 PPT（MD5 完全一致）。经逐文件校验，第 8 课原始代码目录中的全部可执行项目与文档（共 23 个文件，含 `embedding_project`、`chroma_project`、`naiverag_project`、`naiverag_project文档`，其中 2 个 `requirements.txt` 仅存在 UTF-16 与 UTF-8 编码差异）与 [`projects/09-naive-rag`](../09-naive-rag) **100% 内容一致**。

为避免在仓库中产生重复代码，本目录仅保留以下 **2 个零外部依赖的单文件 HTML 交互图解**；其余可执行项目与环境变量模板请直接访问 `projects/09-naive-rag`：

## 本目录文件

| 文件 | 说明 | 对应课程章节 |
| :--- | :--- | :--- |
| [`语义切分机制图解.html`](./语义切分机制图解.html) | 语义切分交互图解：滑动窗口 `window_size`、`novelty` 与动态阈值 `threshold = μ + λσ` 实时调参演示 | P14–P15 Naive RAG 文档分块 |
| [`文档向量/文本是怎么变成向量的.html`](./文档向量/文本是怎么变成向量的.html) | 文本向量化与 2D 语义空间、相似度检索交互图解 | P17 嵌入模型与文档向量化 |

## 共享核心代码导航（位于 `projects/09-naive-rag`）

- 环境变量模板：[`.env.example`](../09-naive-rag/.env.example)
- 嵌入模型调用：[`embedding_project`](../09-naive-rag/embedding_project)（`embedding_qwen.py` · `embedding_ollama.py`）
- Chroma 向量库演示：[`chroma_project`](../09-naive-rag/chroma_project)（`chroma.py` · `ChromaDB使用1.py`）
- HR 制度智能问答实战：[`naiverag_project`](../09-naive-rag/naiverag_project) · [`naiverag_project文档`](../09-naive-rag/naiverag_project文档) · [`带详细注释的代码`](../09-naive-rag/带详细注释的代码)
