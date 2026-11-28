# 数据目录说明

为保持仓库轻量化，已排除以下大体积数据文件与可重建向量索引：

- `初赛训练数据集.pdf` / `Lynk&Co领克汽车用户操作手册.pdf`（约 15 MB，运行 `chunk_size_eval.py`、`automobile_handbook.py` 等脚本前请放入本目录）
- `faiss_index/`（约 32 MB，首次运行评估脚本时会自动向量化并重建缓存）
