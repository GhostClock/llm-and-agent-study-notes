"""
企业合同风险初审 Skill —— Web 上传入口（异步任务 + 实时进度）
================================================

【修复说明】审核全流程约 100 秒（多次 LLM 调用 + MCP），原实现把整个流程
同步放在 HTTP 请求里执行，浏览器这段时间无任何反馈，看起来像「卡死」。
现改为：
    上传 → 立即返回(303 跳转进度页) → 后台任务执行审核 → 前端每 2s 轮询进度
    → 完成自动跳转结果页（摘要 + 完整报告 + 下载）。

另外：MCP 工具池在服务启动时构建一次、全局复用，避免每次上传都拉起两个
MCP 进程导致资源堆积、后续上传真正挂起。

启动：python web_app.py    访问：http://127.0.0.1:8000
"""
import asyncio
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, File, UploadFile
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
)

load_dotenv()

BASE = Path(__file__).parent
INPUT_DIR = BASE / "data" / "input"
OUTPUT_DIR = BASE / "data" / "output"

from main import build_mcp_tools, run_contract_review, _extract_final_text  # noqa: E402
from skill_package.contract_risk_review.tools import (  # noqa: E402
    assess_clause,
    parse_document_local,
    query_risk_rule_local,
)
from flow_log import configure_flow_logger, build_flow_callback  # noqa: E402


# ---------------------------------------------------------------------------
# 生命周期：启动时构建全局工具池（MCP 优先，失败降级本地）；关闭时回收 MCP
# ---------------------------------------------------------------------------
async def init_tools():
    """构建全局工具池。返回 (tools, mcp_client)。"""
    logger = configure_flow_logger()
    try:
        tools, client = await build_mcp_tools()
        tools.append(assess_clause)
        logger.info("[MCP] 工具池就绪：doc-parser / risk-rule-db + 自定义工具")
        return tools, client
    except Exception as exc:  # noqa: BLE001 —— 兜底机制
        logger.warning("[兜底] MCP 启动失败，使用本地工具池：%s", exc)
        return [assess_clause, parse_document_local, query_risk_rule_local], None


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.tasks = {}          # task_id -> 任务状态
    # 全局 flow logger：所有审核任务的控制台/文件日志共用（回调按任务新建，避免并发串扰）
    app.state.flow_logger = configure_flow_logger()
    app.state.flow_logger.info("[Web] 服务启动，调用轨迹将打印到控制台并落盘 data/logs/flow.log")
    app.state.tools, app.state.mcp_client = await init_tools()
    yield
    # 服务关闭：回收 MCP client 与其 stdio 子进程，避免残留
    client = getattr(app.state, "mcp_client", None)
    if client is not None:
        try:
            await client.__aexit__(None, None, None)
            app.state.flow_logger.info("[MCP] 工具池已释放")
        except Exception:  # noqa: BLE001
            pass


app = FastAPI(title="企业合同风险初审 Skill — 上传入口", lifespan=lifespan)


# ---------------------------------------------------------------------------
# 后台任务：执行审核闭环，逐步更新任务状态
# ---------------------------------------------------------------------------
def find_report_for(filename: str) -> Path | None:
    """定位本次审核生成的报告文件（报告名随合同文件名变化）。

    优先按「合同名_风险初审报告.md」精确匹配，兼容无下划线变体，
    最后兜底取 output 目录最近修改的 .md（用于 Agent 命名偏差场景）。
    """
    stem = Path(filename).stem
    for candidate in (f"{stem}_风险初审报告.md", f"{stem}风险初审报告.md"):
        p = OUTPUT_DIR / candidate
        if p.exists():
            return p
    mds = sorted(
        OUTPUT_DIR.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True
    )
    return mds[0] if mds else None


async def _run_review_task(task_id: str, request: str):
    task = app.state.tasks[task_id]
    logger = app.state.flow_logger
    # 每个任务独立 callback：并发上传互不干扰，且把调用轨迹写进同一份 flow.log
    callback = build_flow_callback(logger)

    def progress(step: str):
        task["step"] = step
        logger.info(f"[任务 {task_id}] {step}")

    try:
        result = await run_contract_review(
            request, progress=progress, tools_override=app.state.tools, callbacks=[callback]
        )
        task["summary"] = _extract_final_text(result)
        report = find_report_for(task["filename"])
        task["report_name"] = report.name if report else ""
        task["report_md"] = report.read_text(encoding="utf-8") if report else ""
        task["status"] = "done"
        logger.info(f"[任务 {task_id}] 完成，报告：{task.get('report_name', '')}")
    except Exception as exc:  # noqa: BLE001
        task["status"] = "error"
        task["error"] = f"{type(exc).__name__}: {exc}"
        logger.error(f"[任务 {task_id}] 失败：{exc}")


# ---------------------------------------------------------------------------
# 页面模板（纯手写，无前端依赖）
# ---------------------------------------------------------------------------
PAGE_CSS = """
    body{font-family:'Microsoft YaHei',system-ui,sans-serif;background:#f5f7fa;margin:0;color:#1f2937}
    .wrap{max-width:860px;margin:0 auto;padding:32px 20px 60px}
    header{background:linear-gradient(135deg,#1e3a5f,#2c5f8a);color:#fff;border-radius:12px;padding:28px 32px;margin-bottom:24px}
    header h1{margin:0 0 8px;font-size:22px}
    header p{margin:0;opacity:.85;font-size:13px;line-height:1.7}
    .card{background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:24px 28px;margin-bottom:20px;box-shadow:0 1px 3px rgba(0,0,0,.04)}
    .card h2{margin:0 0 14px;font-size:16px;border-left:4px solid #2c5f8a;padding-left:10px}
    input[type=file]{display:block;width:100%;padding:14px;border:2px dashed #cbd5e1;border-radius:8px;background:#fafbfc;margin-bottom:14px;box-sizing:border-box}
    button{background:#2c5f8a;color:#fff;border:none;padding:12px 28px;border-radius:8px;font-size:15px;cursor:pointer}
    button:hover{background:#1e3a5f}
    .tag{display:inline-block;background:#eef4fb;color:#2c5f8a;border-radius:999px;padding:3px 10px;font-size:12px;margin:2px 4px 2px 0}
    .summary{background:#f8fafc;border-radius:8px;padding:16px;font-size:13px;line-height:1.8;white-space:pre-wrap}
    .report{line-height:1.8;font-size:14px}
    .report h2{font-size:17px;margin:18px 0 8px}
    .report h3{font-size:15px;margin:14px 0 6px;color:#2c5f8a}
    .report h4{font-size:14px;margin:12px 0 4px;color:#b45309}
    .report ul{margin:4px 0 10px;padding-left:22px}
    .report li{margin:3px 0}
    .report p{margin:6px 0}
    a.download{display:inline-block;background:#16a34a;color:#fff;padding:10px 22px;border-radius:8px;text-decoration:none;margin-top:6px}
    a.back{display:inline-block;margin-top:10px;color:#2c5f8a;text-decoration:none}
    .spinner{width:44px;height:44px;border:4px solid #dbe4ee;border-top-color:#2c5f8a;border-radius:50%;animation:spin 1s linear infinite;margin:0 auto 18px}
    @keyframes spin{to{transform:rotate(360deg)}}
    .center{text-align:center;padding:24px 0}
    .step-text{font-size:15px;color:#374151}
    .elapsed{font-size:12px;color:#9ca3af;margin-top:8px}
    .steps{font-size:12px;color:#6b7280;line-height:2;margin-top:16px}
"""

INDEX_HTML = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>企业合同风险初审 Skill</title><style>{PAGE_CSS}</style></head>
<body><div class="wrap">
  <header>
    <h1>📄 企业合同风险初审 Skill（Deep Agents 实战）</h1>
    <p>上传合同 → 平台动态路由挂载 Skill → Agent 按主流程初审 → 报告自动落盘 data/output</p>
  </header>
  <div class="card">
    <h2>上传合同文件</h2>
    <form action="/upload" method="post" enctype="multipart/form-data">
      <input type="file" name="file" accept=".txt,.md,.pdf,.doc,.docx" required>
      <button type="submit">上传并开始初审</button>
    </form>
    <div style="margin-top:12px;font-size:12px;color:#6b7280">
      推荐格式：<span class="tag">.txt</span><span class="tag">.md</span>
      <span style="margin-left:6px">PDF/Word 在演示环境以纯文本直读模拟</span>
    </div>
  </div>
  <div class="card">
    <h2>技术链路（对应课程章节）</h2>
    <div style="font-size:13px;line-height:2;color:#374151">
      <span class="tag">上传</span> → <span class="tag">动态路由</span>（第九章）
      → <span class="tag">Skill 按需挂载</span>（第五章）
      → <span class="tag">内置 VFS 六大指令</span>（第三章）
      → <span class="tag">自定义工具 assess_clause</span>（第二章）
      → <span class="tag">MCP doc-parser / risk-rule-db</span>（第二章）
      → <span class="tag">渐进披露 reference 按需加载</span>（第七章）
      → <span class="tag">报告落盘 data/output</span>（第九章）
    </div>
  </div>
</div></body></html>"""


def progress_page(task_id: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>初审进行中</title><style>{PAGE_CSS}</style></head>
<body><div class="wrap">
  <header><h1>⏳ 合同初审进行中</h1>
    <p>Skill 已挂载，Agent 正在分步执行主流程。审核需调用大模型多次，通常需要 1~2 分钟，请稍候。</p>
  </header>
  <div class="card">
    <div class="center">
      <div class="spinner"></div>
      <div class="step-text" id="step">文件已保存，等待启动审核…</div>
      <div class="elapsed" id="elapsed">已运行 0 秒</div>
      <div class="steps">
        执行链路：<b>ls 浏览目录 → read_file 读取合同 → grep 检索风险关键词 →
        assess_clause 风险比对 → read_file 按需加载规则库 → write_file 生成报告</b>
      </div>
    </div>
  </div>
</div>
<script>
  const start = Date.now();
  async function poll() {{
    try {{
      const r = await fetch('/api/status/{task_id}');
      const d = await r.json();
      document.getElementById('step').textContent = d.step || '执行中…';
      document.getElementById('elapsed').textContent =
        '已运行 ' + Math.floor((Date.now() - start) / 1000) + ' 秒';
      if (d.status === 'done' || d.status === 'error') {{
        location.href = '/result/{task_id}';
      }}
    }} catch (e) {{}}
  }}
  setInterval(poll, 2000);
  poll();
</script>
</body></html>"""


def md_to_html(md: str) -> str:
    """极简 Markdown → HTML（标题/加粗/列表），保证报告阅读体验，无额外依赖。"""
    out, in_list = [], False
    for line in md.splitlines():
        line = line.rstrip()
        if not line:
            if in_list:
                out.append("</ul>")
                in_list = False
            continue
        if line.startswith("### "):
            if in_list:
                out.append("</ul>"); in_list = False
            out.append(f"<h4>{line[4:]}</h4>")
        elif line.startswith("## "):
            if in_list:
                out.append("</ul>"); in_list = False
            out.append(f"<h3>{line[3:]}</h3>")
        elif line.startswith("# "):
            if in_list:
                out.append("</ul>"); in_list = False
            out.append(f"<h2>{line[2:]}</h2>")
        elif line.startswith("- ") or re.match(r"^\d+\.\s", line):
            text = re.sub(r"^\d+\.\s", "", line)
            text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
            if not in_list:
                out.append("<ul>"); in_list = True
            out.append(f"<li>{text}</li>")
        else:
            if in_list:
                out.append("</ul>"); in_list = False
            text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", line)
            out.append(f"<p>{text}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def result_page(task: dict) -> str:
    filename = task["filename"]
    report_name = task.get("report_name") or "风险初审报告.md"
    summary = task.get("summary", "")
    report_html = md_to_html(task.get("report_md", "")) if task.get("report_md") else "<p>报告文件未生成</p>"
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>初审结果 — {filename}</title><style>{PAGE_CSS}</style></head>
<body><div class="wrap">
  <header>
    <h1>✅ 初审完成</h1>
    <p>合同：{filename} ｜ 已挂载 contract-risk-review Skill 完成全流程，报告已落盘 data/output/{report_name}</p>
  </header>
  <div class="card">
    <h2>Agent 输出摘要</h2>
    <div class="summary">{summary}</div>
  </div>
  <div class="card">
    <h2>完整风险初审报告</h2>
    <div class="report">{report_html}</div>
    <a class="download" href="/reports/{report_name}" download>⬇ 下载报告（.md）</a>
  </div>
  <a class="back" href="/">← 继续上传下一份合同</a>
</div></body></html>"""


def error_page(task: dict) -> str:
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>初审失败</title><style>{PAGE_CSS}</style></head>
<body><div class="wrap">
  <header><h1>⚠️ 初审执行失败</h1>
    <p>合同：{task["filename"]}</p></header>
  <div class="card">
    <h2>错误信息</h2>
    <div class="summary">{task.get("error", "未知错误")}</div>
    <p style="font-size:12px;color:#6b7280;margin-top:12px">
      排查建议：检查 .env 中 DEEPSEEK_API_KEY 是否有效、网络是否通畅；详细日志见运行 web_app 的终端。
    </p>
  </div>
  <a class="back" href="/">← 返回重新上传</a>
</div></body></html>"""


# ---------------------------------------------------------------------------
# 路由
# ---------------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
async def index():
    return INDEX_HTML


@app.post("/upload")
async def handle_upload(file: UploadFile = File(...)):
    logger = configure_flow_logger()
    # ① 保存上传的合同（防目录穿越）
    filename = Path(file.filename or "").name or "合同.txt"
    dest = INPUT_DIR / filename
    dest.write_bytes(await file.read())
    logger.info(f"[上传] {file.filename} → {dest}")

    # ② 提交后台任务，立即跳转进度页（不再让浏览器干等 100 秒）
    task_id = uuid.uuid4().hex[:12]
    app.state.tasks[task_id] = {
        "status": "pending",
        "step": "文件已保存，等待启动审核…",
        "filename": filename,
        "summary": "",
        "report_md": "",
        "report_name": "",
        "error": "",
    }
    asyncio.create_task(_run_review_task(task_id, f"帮我初审 data/input/{filename}"))
    return RedirectResponse(url=f"/status/{task_id}", status_code=303)


@app.get("/status/{task_id}", response_class=HTMLResponse)
async def status_page(task_id: str):
    task = app.state.tasks.get(task_id)
    if not task:
        return HTMLResponse("<h3>任务不存在，请重新上传</h3><p><a href='/'>返回首页</a></p>", status_code=404)
    if task["status"] in ("done", "error"):
        return RedirectResponse(url=f"/result/{task_id}", status_code=303)
    return progress_page(task_id)


@app.get("/api/status/{task_id}")
async def api_status(task_id: str):
    task = app.state.tasks.get(task_id)
    if not task:
        return JSONResponse({"status": "missing", "step": "任务不存在"})
    return JSONResponse({"status": task["status"], "step": task["step"]})


@app.get("/result/{task_id}", response_class=HTMLResponse)
async def result_page_view(task_id: str):
    task = app.state.tasks.get(task_id)
    if not task:
        return HTMLResponse("<h3>任务不存在，请重新上传</h3><p><a href='/'>返回首页</a></p>", status_code=404)
    if task["status"] == "done":
        return result_page(task)
    if task["status"] == "error":
        return error_page(task)
    return RedirectResponse(url=f"/status/{task_id}", status_code=303)


@app.get("/reports/{name}")
async def get_report(name: str):
    p = OUTPUT_DIR / Path(name).name  # 防目录穿越
    if p.exists():
        return FileResponse(p, filename=p.name, media_type="text/markdown; charset=utf-8")
    return HTMLResponse("<h3>报告不存在</h3>", status_code=404)


if __name__ == "__main__":
    print("启动上传入口：http://127.0.0.1:8000")
    uvicorn.run(app, host="127.0.0.1", port=8001)
