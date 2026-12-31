# 30. 大模型微调技术准备 —— 环境检测、数据预处理与手写 LoRA（L4-P02）

对应课程：**第 30 课《L4-P02 大模型微调技术准备》（主讲人：陈老师，`L4-P02-讲义-1.pdf` 46 页 · `L4-P02-手册.pdf` 4 页）**，归属阶段：**L4 模型微调与部署**。

本项目对应微调实战前的三项核心技术准备：**微调环境与 GPU 自检**、**Alpaca 格式指令数据清洗与分布分析**、以及 **PyTorch 从零手写 `LoRALinear` 低秩适配层（含推理权重合并/反合并验证）**。

> **轻量化数据说明**：原课程压缩包中的 `ex2_data_10k.jsonl`（10,000 条，28.3 MB）、`ex4_data_5000.jsonl`（5,000 条，3.5 MB）及脚本运行产物 `data_clean.jsonl`（27.0 MB）合计约 58.8 MB。为遵循知识库仓库轻量化与零冗余原则，本目录已**剔除生成产物 `data_clean.jsonl`**，并对两个原始 JSONL 各截取**前 50 条合法样例**保留原文件名，保证 [`ex2_data_preprcoess.py`](./ex2_data_preprcoess.py) 可直接开箱运行；全量数据集请见本地课程原始压缩包。

## 核心实验流程与 LoRA 旁路原理

```mermaid
flowchart LR
    subgraph Prep["微调前三大技术准备"]
        E1["实践 1：环境与模型验证<br/>ex1_check_env.py / ex1_load_llm.py"] --> E2["实践 2：数据清洗与分析<br/>ex2_data_preprcoess.py -> data_clean.jsonl"]
        E2 --> E3["实践 3：手写 LoRALinear<br/>ex3_lora_sample.py"]
    end

    subgraph LoRA["LoRALinear 前向与推理合并原理"]
        X["输入 x"] --> W["冻结权重 W (requires_grad=False)<br/>base = x @ W^T + bias"]
        X --> D["lora_dropout(x)"] --> A["可训练矩阵 A<br/>(r x in_features, 均匀小初始化)"] --> B["可训练矩阵 B<br/>(out_features x r, 全零初始化)"]
        B --> S["缩放 scale = lora_alpha / r"]
        W --> Add(("相加输出 y"))
        S --> Add
    end
```

## 文件清单

| 文件 | 说明 |
| :--- | :--- |
| [`ex1_check_env.py`](./ex1_check_env.py) | 微调环境全项检测脚本（Python 版本、CUDA/GPU 显存、7 大微调核心库版本与 PyTorch/Transformers 冒烟测试） |
| [`ex1_load_llm.py`](./ex1_load_llm.py) | 半精度（`torch.float16`）加载本地 `Qwen1.5-1.8B` 并执行医疗问诊文本生成测试 |
| [`ex2_data_preprcoess.py`](./ex2_data_preprcoess.py) | Alpaca JSONL 清洗与分析脚本（正则去多余空白、过滤 `len <= 5` 短样本、去重、写出 `data_clean.jsonl`、绘制回答长度直方图与 Top 20 中文高频词） |
| [`ex3_lora_sample.py`](./ex3_lora_sample.py) | PyTorch 手写 `LoRALinear` 层实现：冻结基座权重、仅训练 `A`/`B`（及可选 `bias`），支持 `merge_weights()` 与 `unmerge_weights()` 零误差切换 |
| [`ex2_data_10k.jsonl`](./ex2_data_10k.jsonl) | 轻量样例数据集（截取自原 10,000 条 Alpaca 指令数据的前 50 条，供 `ex2_data_preprcoess.py` 直接运行） |
| [`ex4_data_5000.jsonl`](./ex4_data_5000.jsonl) | 轻量样例数据集（截取自原 5,000 条指令数据的前 50 条，供扩展微调练习参考） |
| [`requirements.txt`](./requirements.txt) | 微调基础、PEFT、量化及数据可视化依赖清单 |

## 快速开始

### 1. 安装依赖

```bash
# 本地通用环境
pip install -r requirements.txt

# 若在 MoPaaS 平台的 vLLM 预置镜像中运行（按课程手册建议）：
pip install bitsandbytes --no-dependencies
pip install wandb
export HF_ENDPOINT="https://hf-mirror.com"
```

### 2. 依次执行三项实践

```bash
# 实践 1：环境与 GPU 校验
python ex1_check_env.py

# 实践 1（续）：加载本地 Qwen1.5-1.8B 推理验证（需先将模型下载至 ../models/Qwen1.5-1.8B）
python ex1_load_llm.py

# 实践 2：数据清洗与统计分析（直接读取本目录 50 条样例 ex2_data_10k.jsonl 并生成 data_clean.jsonl）
python ex2_data_preprcoess.py

# 实践 3：运行手写 LoRALinear 层，验证可训练参数与 merge/unmerge 数值一致性（支持 CPU/GPU）
python ex3_lora_sample.py
```

## 工程避坑说明

1. **原脚本文件名拼写**：[`ex2_data_preprcoess.py`](./ex2_data_preprcoess.py) 保留了原始课件文件名（`preprcoess`），调用时请保持一致。
2. **无图形界面环境运行 `ex2_data_preprcoess.py`**：脚本末尾调用了 `plt.show()` 且设置了中文字体 `SimHei`；在 Linux 服务器/终端无 GUI 环境下，建议改为 `plt.savefig("output_len_dist.png")` 保存图像。
3. **`ex1_load_llm.py` 硬编码 CUDA 设备**：第 19 行直接调用 `.to("cuda")`，仅适用于已配置 NVIDIA GPU 的环境；CPU 测试时需改为 `.to(model.device)`。
4. **不要提交运行产物**：运行 `ex2_data_preprcoess.py` 会在当前目录生成 `data_clean.jsonl`，提交代码前请按需清理或忽略。
