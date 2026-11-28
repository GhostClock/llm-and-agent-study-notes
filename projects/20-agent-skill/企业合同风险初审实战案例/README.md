# 企业合同风险初审 Skill —— 完整实战闭环案例

基于 **LangChain deepagents + DeepSeek** 的企业级 Skill 实战工程，把「企业 Agent Skills 全栈实战」课程的全部核心知识点落成一个可运行的项目。

## 一、运行准备

```bash
pip install -r requirements.txt
cp .env.example .env          # 填入 DEEPSEEK_API_KEY，model 填控制台实际 model id
python main.py                # 命令行：初审 data/input/采购合同样例.txt
python main.py "帮我审核一下 data/input/采购合同样例.txt"   # 命令行：自定义指令
python main.py --verbose "帮我初审 data/input/采购合同样例.txt"  # 额外打印每次 LLM 请求/响应全文
python web_app.py             # Web 上传入口：浏览器打开 http://127.0.0.1:8001
```

> model id 以 DeepSeek 开放平台控制台为准；示例默认 `deepseek-v4-flash`。
> 若某依赖与本机版本冲突，可去掉 requirements.txt 中的版本号重新 `pip install`。

## 一·二、Web 上传入口（用户上传合同）

实现第九章完整场景的「**用户上传合同 → Agent 自动初审 → 报告生成/下载**」闭环：

```bash
python web_app.py             # 然后浏览器访问 http://127.0.0.1:8001
```

- 上传任意合同（推荐 .txt / .md）→ 自动保存到 `data/input/` → 触发初审 Skill 全流程 → 页面展示摘要 + 完整报告 + 下载按钮。
- 报告按合同文件名独立落盘在 `data/output/`，命名规则「合同名_风险初审报告.md」（如 `采购合同样例_风险初审报告.md`），下载接口 `/reports/<报告文件名>`。

> 若 8001 端口被占用：先确认是否有残留的旧版 web 进程（`netstat -ano | findstr :8001`，然后 `taskkill /PID <进程号> /F`），再重新启动。

## 一·三、调用流程可视化（控制台 + 日志文件双通道）

运行任何入口，Agent 的每一步调用都会**实时**打印到控制台，并**镜像落盘**到 `data/logs/flow.log`——不再是个黑盒：

```
[用户输入] 帮我初审 data/input/采购合同样例.txt
[路由] 意图识别 → contract-risk-review
[模型调用 #1] ChatOpenAI
    └─ 完成 2.5s  tokens 入/出 7175/190
[工具调用] read_file({'file_path': '/data/input/采购合同样例.txt'})
    └─ 返回 (0.0s) 1	采购合同 …
[工具调用] assess_clause({'clause_text': '…违约金 30%…'})
    └─ 返回 (0.0s) [高风险] 命中规则「违约金」…
[模型调用 #3] ChatOpenAI        ← 每次模型思考都是独立一次调用
[MCP] 接入成功：doc-parser / risk-rule-db
[卸载] Skill 已卸载，MCP 会话已释放，沙箱已回收
```

能看到什么：
- **模型调用**：第几次调用、耗时、Token 入/出；`--verbose` 或 `FLOW_LOG_LEVEL=DEBUG` 时追加每次请求/响应全文。
- **工具调用**：工具名 + 入参 + 返回结果预览 + 耗时（含内置 VFS 六大指令 / `assess_clause` / MCP 工具）。
- **MCP 协议流量**：`Processing request of type ListToolsRequest / CallToolRequest` 等（MCP 服务子进程的 INFO 日志）。

开关（环境变量）：
| 变量 | 默认 | 说明 |
|---|---|---|
| `FLOW_LOG_LEVEL` | `INFO` | `INFO`=摘要；`DEBUG`=追加 LLM 请求/响应全文（Token 消耗大） |
| `FLOW_LOG_FILE` | `data/logs/flow.log` | 自定义日志文件路径 |
| `MCP_LOG_LEVEL` | `INFO` | MCP 服务子进程日志级别（`WARNING` 可关掉协议流量） |

## 二、目录结构

```
企业合同风险初审实战案例/
├── main.py                     # 命令行入口：模型/Skill加载/沙箱权限/MCP接入/动态路由/闭环
├── web_app.py                  # Web 上传入口：用户上传合同 → 自动初审 → 报告展示/下载（FastAPI）
├── flow_log.py                 # 调用流程可视化：FlowCallback + 双通道 logger（控制台/flow.log）
├── requirements.txt
├── .env.example                # DeepSeek 配置（复制为 .env）
├── skill_package/
│   └── contract_risk_review/   # ★ 标准 Skill 包（SKILL.md 工业规范）
│       ├── SKILL.md            #   YAML Frontmatter（平台读）+ 正文（模型读）
│       ├── tools.py            #   自定义工具：assess_clause + 本地兜底工具
│       └── reference/
│           ├── risk_rules.md       # 渐进披露：企业风控规则库（单一事实来源）
│           └── report_template.md  # 渐进披露：报告模板（按需加载）
├── mcp/                        # MCP 服务（第二类工具：标准系统对接）
│   ├── doc_parser_server.py    #   企业文档解析系统
│   └── risk_db_server.py       #   企业风控规则库
└── data/
    ├── input/                  # 待审合同（Agent 只读）；Web 上传的文件也保存到这里
    │   ├── 采购合同样例.txt
    │   └── 技术服务合同样例.txt
    ├── output/                 # 风险报告落盘（Agent 只写）
    └── logs/                   # flow.log：调用流程日志（运行后自动生成）
```

## 三、课程知识点 → 工程落地对照

| 课程章节 | 知识点 | 本工程落点 |
|---|---|---|
| 第二章 | 三大工具体系 | 内置 VFS 六大指令（deepagents 自带）/ 自定义 `assess_clause` / MCP `doc-parser`+`risk-rule-db` |
| 第三章 | 虚拟文件系统 | `ls / read_file / write_file / grep / glob` 由 Agent 在 SKILL.md 主流程中调度 |
| 第四章 | 三层安全 | 沙箱 `FilesystemBackend(root_dir=项目目录)` + 文件权限 `FilesystemPermission` + 工具白名单（只装必要工具） |
| 第七章 | SKILL.md 工业规范 + 渐进披露 | `SKILL.md`（YAML 平台读/正文模型读）；`risk_rules.md`、`report_template.md` 由 Agent 按需 `read_file` |
| 第八章 | 工作流设计 + 动态加载路由 | SKILL.md 主流程八步；`route_intent()` 按意图挂载/卸载 Skill |
| 第九章 | 完整实战闭环 | 接收合同 → 初审 → 生成报告 → 保存 `data/output/` → 输出摘要 → 卸载 Skill |

## 四、完整闭环运行轨迹（预期）

```
[用户输入] 帮我初审 data/input/采购合同样例.txt
[路由] 意图识别 → contract-risk-review
[加载] 按需挂载 Skill: contract-risk-review（工具 + 权限 + 工作流）
[Skill] 已加载 contract_risk_review，YAML 配置：id: contract-risk-review
[MCP] doc-parser / risk-rule-db 接入成功
        ↓  Agent 分步执行：ls → read_file → grep → assess_clause →
             read_file(risk_rules.md) → read_file(report_template.md) → write_file
[Agent 最终输出] 报告路径 + 总体风险等级 + 需人工复核摘要
[卸载] Skill 已卸载，MCP 会话已释放，沙箱已回收
[报告] 请检查 data/output/ 目录，报告已按合同文件名独立命名（如《采购合同样例_风险初审报告.md》）
```

## 五、学员作业（老师可照此布置）

**任务**：让学员基于本工程改造成「供应商资质审核 Skill」或自定义主题 Skill。

| 框架已给（不用改） | 学员要写（核心工作量） |
|---|---|
| main.py、MCP 服务、deepagents 底座 | 新建 `skill_package/<新技能>/SKILL.md`（YAML + 主流程） |
| 内置 VFS、沙箱、权限、路由 | 编写 `reference/` 下的规则库与模板（渐进披露） |
| DeepSeek 接入 | 如需要，新增自定义工具函数并注册到 tools 列表 |
| 样例数据与验收流程 | 放入待处理的 `data/input/` 业务文件 |

**验收标准（老师评分用）**：
- [ ] `data/output/` 生成了结构完整的报告文件
- [ ] 报告命中样例中的高风险/中风险/低风险条款且分级正确
- [ ] 高风险项标注了「需人工复核」
- [ ] 换一份新合同能直接跑通（不写死路径/内容）
- [ ] 加一个无关指令（如「你好」）→ 走普通对话，不挂载 Skill（验证路由）

## 六、常见问题

- **MCP 启动失败**：main.py 会自动降级本地工具并继续运行；排查时单独跑 `python mcp/doc_parser_server.py` 看报错。
- **调用流程看不到 / 想更详细**：控制台与 `data/logs/flow.log` 是双通道；日志太简略就开 `FLOW_LOG_LEVEL=DEBUG`（含 LLM 全文），想看更少就 `MCP_LOG_LEVEL=WARNING` 关掉 MCP 协议流量。
- **文件权限误伤**：如 Agent 无法写 output，检查 `build_permissions()` 中路径前缀是否与项目根目录相对路径一致；演示可先注释权限规则。
- **deepagents API 变动**：本工程锁定 `deepagents==0.6.12`；如升级，`create_deep_agent` / `FilesystemPermission` / `FilesystemBackend` 的导入路径以官方文档为准。
