# 33. LoRA 与 Prompt Tuning 参数高效微调实战（L4-P04）

对应课程：**第 33 课《L4-P04 大模型微调实例：LoRA 微调、Prompt Tuning 微调》（主讲人：陈老师，`L4-P04-讲义.pdf` 50 页 · `L4-P04-手册.pdf` 6 页）**，归属阶段：**L4 模型微调与部署**。

本项目围绕 Hugging Face **PEFT** 生态，覆盖 **LoRA 参数量对比**、**SFT vs LoRA vs Prompt Tuning 显存与前/反向耗时基准压测**，以及基于 `Qwen1.5-1.8B-Chat` 的 **LoRA 微调**与 **PromptEncoder（MLP 软提示重参数化）微调**完整端到端脚本。

> **跨课零重复复用说明**：本课训练脚本引用的 `ex4_meddata_10000.jsonl` 与日志绘图脚本 `ex2_plot_log.py` 与第 32 课字节完全一致。为遵循知识库「零冗余、零跨项目 MD5 重复」规范，本目录不重复拷贝上述文件；运行前请直接复用 [`../32-sft-and-instruction-data/ex1_meddata_10000.jsonl`](../32-sft-and-instruction-data/ex1_meddata_10000.jsonl)（50 条轻量样例，或本地全量包）与 [`../32-sft-and-instruction-data/ex2_plot_log.py`](../32-sft-and-instruction-data/ex2_plot_log.py)。

## PEFT 微调与性能对比架构

```mermaid
flowchart LR
    Base["基座模型<br/>Qwen1.5-1.8B / 1.8B-Chat<br/>(总参 1836.83M)"]
    Base --> Inspect["实践 1：参数解剖<br/>ex1_show_model.py<br/>LoRA 仅 1.57M 可训练 (~0.085%)"]
    Base --> Bench["性能与显存压测套件<br/>test_model.py / test_lora.py / test_prompttuning.py"]
    Base --> LoRA["实践 2：LoRA 微调<br/>ex2_lora_train.py<br/>LoraConfig(r=8, alpha=16, q_proj/v_proj)"]
    Base --> PT["实践 3：Prompt Tuning 微调<br/>ex3_prompt_train.py<br/>PromptEncoderConfig(20 tokens, MLP 128)"]

    LoRA --> Eval["TensorBoard (tensorboard.txt)<br/>+ ../32-sft-and-instruction-data/ex2_plot_log.py"]
    PT --> Eval
```

## 文件清单

| 文件 | 说明 |
| :--- | :--- |
| [`ex1_show_model.py`](./ex1_show_model.py) | 加载 `Qwen1.5-1.8B`，对比注入 LoRA（`r=8`, `q_proj`/`v_proj`）前后总参数量与可训练参数量并落盘 `model_info.txt` |
| [`ex2_lora_train.py`](./ex2_lora_train.py) | `Qwen1.5-1.8B-Chat` LoRA 微调全流程（注入 `LoraConfig`、`fp16=True`、`lr=2e-4`、显存监控、`PeftModel` 挂载推理） |
| [`ex3_prompt_train.py`](./ex3_prompt_train.py) | `Qwen1.5-1.8B-Chat` 软提示微调全流程（使用 PEFT `PromptEncoderConfig` + `MLP` 重参数化，20 个虚拟 token，隐藏维 128） |
| [`test_model.py`](./test_model.py) | 3 层全连接玩具网络（`512->512->512->1`）Base vs LoRA (`r=2`) 前向与反向计算耗时基准对比（对应讲义 P28） |
| [`test_lora.py`](./test_lora.py) | 真实开源模型 `Qwen1.5-1.8B-Chat` Base SFT vs LoRA 训练/推理耗时与 GPU 显存峰值对比脚本（对应讲义 P29） |
| [`test_prompttuning.py`](./test_prompttuning.py) | 真实开源模型 `Qwen1.5-1.8B-Chat` Base SFT vs Prompt Tuning 训练/推理耗时与 GPU 显存峰值对比脚本（对应讲义 P39） |
| [`tensorboard.txt`](./tensorboard.txt) | MoPaaS / 本地环境启动 TensorBoard（端口 `7006`，`--bind_all`）命令速查 |
| [`requirements.txt`](./requirements.txt) | PEFT（LoRA / PromptEncoder）、Transformers 训练与可视化依赖清单 |

## 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 实践 1：查看 LoRA 注入前后参数量对比（需准备 ../models/Qwen1.5-1.8B）
python ex1_show_model.py

# 3. 性能与显存对比基准压测
python test_model.py
python test_lora.py --model_type base --mode train
python test_lora.py --model_type lora --mode train
python test_prompttuning.py --model_type pt --mode train

# 4. 实践 2 & 3：运行 LoRA / Prompt Tuning 微调（复用第 32 课医疗样例数据）
cp ../32-sft-and-instruction-data/ex1_meddata_10000.jsonl ./ex4_meddata_10000.jsonl
python ex2_lora_train.py
python ex3_prompt_train.py

# 5. 查看 TensorBoard 与绘制 Loss/显存曲线
tensorboard --logdir=./logs --port=7006 --bind_all
python ../32-sft-and-instruction-data/ex2_plot_log.py
```

## 工程避坑说明

1. **`test_prompttuning.py` 头部注释笔误**：脚本第 11 行注释写为 `python test_lora.py --model_type base/pt`，实际运行应调用 `python test_prompttuning.py --model_type base/pt --mode train/test`。
2. **`preprocess()` 标签掩码 `cutoff` 细节**：[`ex2_lora_train.py`](./ex2_lora_train.py)（第 89–95 行）与 [`ex3_prompt_train.py`](./ex3_prompt_train.py)（第 85–91 行）沿用了第 32 课的预处理逻辑，对 `prompt[:sep_index]` 二次分词时带有 `padding="max_length"`，生产微调时请改为 `padding=False` 确保最后一条 `assistant` 回复标签生效。
3. **PEFT 配置类辨析**：[`ex3_prompt_train.py`](./ex3_prompt_train.py) 实际采用 `PromptEncoderConfig`（`PromptEncoderReparameterizationType.MLP`，即带 MLP 重参数化编码器的 P-Tuning 实现），因此配置了 `encoder_hidden_size=128` 与 `encoder_dropout=0.1`；若需纯软提示向量无编码器版本，可在 PEFT 中切换为 `PromptTuningConfig`。
4. **Prompt Tuning 学习率**：脚本默认沿用了 LoRA 的 `learning_rate=2e-4`；根据讲义 P38 建议，由于 Prompt Tuning 可训练参数极少，若收敛偏慢可调大至 `5e-4 ~ 1e-3`。
