# AGENTS.md - 营销文案助手 Harness 最小可用版

## WHAT（项目是什么）
- 项目名称：AI 多语言产品营销文案生成器
- 技术栈：LangChain + LangGraph + OpenAI API + Python 3.10+
- 目标：为智能手表“WatchX Pro”生成美国、日本、德国三市场的 Amazon/Google 文案，输出 JSON 文件。

## HOW（常用命令与流程）
- 运行主程序：`python run.py`
- 运行测试：`pytest tests/ -v`
- 单步调试：`python -m pdb run.py`
- 查看知识库：`knowledge/` 目录下的 md 文件
- 交接文档格式：markdown，包含“已完成”、“当前进度”、“下一步”、“注意事项”

## RULES（必须遵守的规范）
1. **修改业务代码（src/*.py, tools.py, graph.py）后，必须运行 `pytest tests/`，且全部通过**。
2. 禁止编造产品特性，只能从 `product_specs.md` 读取。
3. 文案必须包含 SEO 关键词（美国市场）且无禁用词。
4. 日本市场禁止使用“お得”“激安”，德国市场提及环保必须同时提供可持续说明。
5. 任何验证失败必须记录到 `error_logs/failures.json`，并触发修复流程。
6. 当对话 token 超过上下文阈值（0.6）时，必须生成交接文档并启动新会话。

## 持续改进
- 每次失败后，系统会尝试自动补充缺失的约束到对应的知识库文件中。
- 人工可定期查看 `error_logs/failures.json`，优化规则。