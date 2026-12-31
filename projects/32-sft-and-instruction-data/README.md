# 32. 指令微调数据构建与全参数 SFT 实战（L4-P03）

对应课程：**第 32 课《L4-P03 大模型微调实例：指令微调数据及 SFT 微调》（主讲人：陈老师，`L4-P03-讲义.pdf` 43 页 · `L4-P03-手册.pdf` 7 页）**，归属阶段：**L4 模型微调与部署**。

本项目完整实现微调前的数据格式工程化流水线（Alpaca 指令转 ChatML、好大夫医疗问诊文本结构化转多轮 ChatML、多源 JSONL 合并）以及基于 Hugging Face `Trainer` 的全参数 SFT 训练、TensorBoard/显存监控与 Loss 曲线可视化。

> **轻量化与零冗余说明**：
> 1. 原课程压缩包内数据与日志合计约 **140 MB**。遵循仓库轻量化原则，本目录已剔除运行日志 `train.log`（425 KB）、脚本派生中间/合并产物（`ex1_data_5000_chatml.jsonl`、`mixed_data_15000.jsonl`）、同课重复副本（`ex1_meddata.jsonl` 与 `ex1_meddata_10000.jsonl` 字节一致）及跨课重复数据（`ex1_data_5000.jsonl` 与 [`../30-finetuning-preparation/ex4_data_5000.jsonl`](../30-finetuning-preparation/ex4_data_5000.jsonl) 字节一致）。
> 2. 保留的 3 份数据文件均为**轻量合法样例**：[`ex1_medtext.txt`](./ex1_medtext.txt)（前 20 条完整病例块）、[`ex1_meddata_10000.jsonl`](./ex1_meddata_10000.jsonl)（前 50 条多轮 ChatML 医疗样本）、[`alpaca_data_cleaned.json`](./alpaca_data_cleaned.json)（前 50 条开源 Alpaca 英文指令样本），便于直接跑通脚本；全量万级数据集见本地课程原始压缩包。

## 数据流水线与 SFT 训练闭环

```mermaid
flowchart LR
    subgraph Data["实践 1：多源数据格式统一 (ChatML)"]
        Raw1["通用 Alpaca 数据<br/>../30-finetuning-preparation/ex4_data_5000.jsonl"] --> C1["ex1_instruction_to_chat.py"]
        Raw2["原始医疗问诊文本<br/>ex1_medtext.txt"] --> C2["ex1_convert_medfile.py"]
        C1 --> M["ex1_merge_jsonl.py<br/>合并为 mixed_data_15000.jsonl"]
        C2 --> M
    end

    subgraph Train["实践 2：全参数 SFT 训练与监测"]
        DS["ex1_meddata_10000.jsonl<br/>(90% 训练 / 10% 验证)"] --> SFT["ex2_sft_train.py<br/>apply_chat_template + Trainer + MemoryCallback"]
        SFT --> TB["TensorBoard (./logs :7006)"]
        SFT --> Plot["ex2_plot_log.py<br/>解析 train.log -> training_curves.png"]
        SFT --> W["保存 ./sft-adapter 并推理测试"]
    end

    Data --> Train
```

## 文件清单

| 文件 | 说明 |
| :--- | :--- |
| [`ex1_instruction_to_chat.py`](./ex1_instruction_to_chat.py) | 将 `instruction / input / output` 三元组批量转换为标准 ChatML `messages` 格式 |
| [`ex1_convert_medfile.py`](./ex1_convert_medfile.py) | 正则解析好大夫原始病例（`Description` + `Dialogue`），将病情描述拆为多轮问答并映射病人/医生角色输出 ChatML JSONL |
| [`ex1_merge_jsonl.py`](./ex1_merge_jsonl.py) | 校验并合并医疗对话与通用指令两份 ChatML JSONL 为混合训练集 |
| [`ex2_sft_train.py`](./ex2_sft_train.py) | 基于 `Qwen1.5-1.8B-Chat` 的完整 SFT 训练脚本（含 ChatML 预处理、`-100` 标签掩码、`MemoryCallback` 显存/Loss 日志、TensorBoard 上报与微调后推理测试） |
| [`ex2_plot_log.py`](./ex2_plot_log.py) | 解析 `train.log` 绘制 Train/Eval Loss 与 GPU 已分配/保留显存双子图（输出 `training_curves.png`；第 33 课共用此脚本） |
| [`utils.py`](./utils.py) | 轻量对话测试语料及 `chat()` / `chat_instruction()` 通用推理辅助函数 |
| [`ex1_medtext.txt`](./ex1_medtext.txt) | 轻量样例（截取自原 42.6 MB 医疗问诊文本的前 20 条完整病例 `id=0..19`） |
| [`ex1_meddata_10000.jsonl`](./ex1_meddata_10000.jsonl) | 轻量样例（截取自原 10,000 条 ChatML 医疗对话的前 50 条，供 `ex2_sft_train.py` 开箱验证） |
| [`alpaca_data_cleaned.json`](./alpaca_data_cleaned.json) | 轻量样例（截取自原 51,760 条开源 Alpaca 英文指令集的前 50 条） |
| [`requirements.txt`](./requirements.txt) | 本课数据处理、SFT 训练与日志可视化依赖清单 |

## 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 格式转换演示（复用第 30 课 50 条样例或使用本地全量数据）
cp ../30-finetuning-preparation/ex4_data_5000.jsonl ./ex1_data_5000.jsonl
python ex1_instruction_to_chat.py
python ex1_merge_jsonl.py

# 3. 启动 SFT 微调（需先将 Qwen1.5-1.8B-Chat 下载至 ../models/Qwen1.5-1.8B-Chat）
python ex2_sft_train.py

# 4. 启动 TensorBoard 或绘制本地 Loss / 显存曲线
tensorboard --logdir=./logs --port=7006
python ex2_plot_log.py
```

## 工程避坑说明

1. **`ex1_convert_medfile.py` 输入输出文件名不一致**：原脚本第 140–142 行默认读取 `ex2_medtext.txt` 并输出 `ex2_meddata.jsonl`，而本课数据文件名为 `ex1_medtext.txt`，运行前请同步修改脚本内文件名或复制/软链对应文件。
2. **`preprocess()` 标签掩码 `cutoff` 细节**：[`ex2_sft_train.py`](./ex2_sft_train.py) 第 76–82 行对 `prompt[:sep_index]` 再次分词时传入了 `padding="max_length"`，会导致 `len(cutoff_ids)` 恒等于 `512`（使 `cutoff < len(input_ids)` 条件不成立、标签全为 `-100`）。实际训练时建议将 `cutoff_ids` 分词处的 `padding="max_length"` 改为 `padding=False`（或 `add_special_tokens=False`），并在训练前抽检 `labels` 中非 `-100` token 数量。
3. **显存与混合精度**：脚本第 41 行与第 107 行的 `fp16=True` / `torch_dtype=torch.float16` 默认被注释（全精度占用显存更高）；若单卡显存有限，可取消注释开启 `fp16` / `bf16` 或改用第 33 课的 LoRA 方案。
