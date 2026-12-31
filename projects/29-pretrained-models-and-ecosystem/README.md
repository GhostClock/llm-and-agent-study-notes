# 29. 预训练模型与开源生态 —— 大模型本地部署与调用实战（L4-P01）

对应课程：**第 29 课《L4-P01 预训练模型与开源生态》（`L4-P01-讲义.pptx` 53 页 · `L4-P01-手册.pptx` 11 页）**，归属阶段：**L4 模型微调与部署**。

本项目覆盖开源大模型（以 `Qwen1.5-1.8B` 与 `deepseek-r1:1.5b` 为例）的三种主流本地部署路线（**Transformers** / **vLLM** / **Ollama**）以及基于 **Gradio** 的单轮/多轮对话 Web Chatbot 构建。所有脚本均已核验无敏感密钥，采用标准 UTF-8 无 BOM 编码。

## 部署与调用架构

```mermaid
flowchart LR
    Model["本地开源模型权重<br/>Qwen1.5-1.8B / DeepSeek-R1-1.5B"]
    Model --> T["Transformers + pipeline<br/>原型研究 · 本地实验"]
    Model --> V["vLLM OpenAI API Server<br/>PagedAttention · 生产高并发 (:8000)"]
    Model --> O["Ollama 本地服务<br/>一键部署 · 个人开发 (:11434)"]

    T --> G1["gradio_app.py<br/>单轮 Web Chatbot (:7862)"]
    T --> G2["gradio_multi_turn.py<br/>近 5 轮记忆 Web Chatbot (:7862)"]
    V --> VC["vllm_request_completion.py<br/>POST /v1/completions"]
    O --> OC["ollama_request_completion.py<br/>POST /api/chat"]
```

## 文件清单

| 文件 | 说明 |
| :--- | :--- |
| [`gradio_app.py`](./gradio_app.py) | 基于 Transformers `pipeline` + `gr.ChatInterface` 的单轮对话 Web Chatbot（监听 `0.0.0.0:7862`） |
| [`gradio_multi_turn.py`](./gradio_multi_turn.py) | 带上下文记忆的多轮对话 Gradio Chatbot（滑动窗口保留最近 5 轮，防显存溢出） |
| [`vllm_request_completion.py`](./vllm_request_completion.py) | 使用 `requests` 调用本地 vLLM OpenAI 兼容 `/v1/completions` 接口 |
| [`ollama_request_completion.py`](./ollama_request_completion.py) | 使用 `requests` 调用本地 Ollama `/api/chat` 接口（默认 `deepseek-r1:1.5b`） |
| [`vlmm_commands.txt`](./vlmm_commands.txt) | vLLM 启动命令与 Hugging Face 国内镜像（`hf-mirror.com`）模型下载命令速查（保留原文件名） |
| [`requirements.txt`](./requirements.txt) | 客户端与 Transformers / Gradio 本地运行依赖清单 |

## 快速开始

### 1. 安装基础依赖

```bash
pip install -r requirements.txt
# 如需在 Linux CUDA GPU 环境运行 vLLM 服务端，请单独安装：
# pip install vllm
```

### 2. 下载模型权重（二选一）

```bash
# 方式 A：通过 Hugging Face 国内镜像下载
export HF_ENDPOINT="https://hf-mirror.com"
huggingface-cli download Qwen/Qwen1.5-1.8B --local-dir ../models/Qwen1.5-1.8B

# 方式 B：通过魔搭 ModelScope 下载
modelscope download --model qwen/Qwen1.5-1.8B --local_dir ../models/Qwen1.5-1.8B
```

### 3. 运行各部署与调用示例

```bash
# 1) 启动单轮 / 多轮 Gradio Chatbot（默认加载 ../models/Qwen1.5-1.8B，端口 7862）
python gradio_app.py
python gradio_multi_turn.py

# 2) 启动 vLLM OpenAI 兼容服务并测试调用
python -m vllm.entrypoints.openai.api_server \
  --model ../models/Qwen1.5-1.8B \
  --served-model-name Qwen1.5-1.8B \
  --port 8000
python vllm_request_completion.py

# 3) 启动 Ollama 并测试调用（需先安装 Ollama 并拉取模型）
ollama pull deepseek-r1:1.5b
python ollama_request_completion.py
```

## 工程避坑说明

1. **原命令文件中的文件名拼写**：[`vlmm_commands.txt`](./vlmm_commands.txt) 末尾写有 `python vllm_request_compeletion.py`，实际脚本文件名为 [`vllm_request_completion.py`](./vllm_request_completion.py)，运行时请注意修正拼写。
2. **模型目录路径**：`gradio_app.py`、`gradio_multi_turn.py` 与 `vlmm_commands.txt` 默认读取相对路径 `../models/Qwen1.5-1.8B`，请确保权重目录位置一致或按实际路径修改 `model_path`。
3. **MoPaaS 平台外部访问**：在 MoPaaS 开发环境运行 Gradio（内部端口 `7862`）后，需在「开发环境 → 详情 → 开放端口」中添加端口映射，并通过分配的外部地址与端口访问。
4. **Transformers 版本兼容**：`torch_dtype="auto"` 建议配合 `transformers >= 4.37`，并在 `pipeline` 中设置 `pad_token_id=tokenizer.eos_token_id` 避免缺少 padding token 报错。
