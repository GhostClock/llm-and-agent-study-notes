# Naive RAG 智能问答系统 — 执行流程梳理

> 这份文档对照代码逐阶段讲解整个程序**从启动**到**问答**的完整链路，
> 每个阶段都给出了对应的入口函数和文件路径。

---

## 0. 整体架构视图

```
浏览器 (用户界面)            chat.html  /  document_upload.html
        │
        ▼ HTTP 请求
app.py (Flask 路由层)
        │
        ├──> rag.py                ── RAG 业务编排
        │       │
        │       ├──> parse_docx.py                     docx → markdown
        │       ├──> structure_aware_chunking.py       markdown → chunks
        │       ├──> chroma.py                          embed + 向量库
        │       └──> function_tools.py (call_qwen)     调 Qwen LLM
        │
        ├──> tools/chat_store.py   ── 会话持久化（JSON 文件）
        │
        └──> 资源：uploads/ + my_chroma_data/ + chat_history/
                                            │
                                            ▼
                                    DashScope (Qwen + Embedding)
```

---

## 1. 阶段 0：服务启动（自上而下）

| 顺序 | 代码 | 做了什么 |
| --- | --- | --- |
| ① | `models.py` 顶层 | `load_dotenv()` → 读 `.env` 注入 `os.environ` |
| ② | `chroma.py` 顶层 | `db = MyVectorDBConnector()` → 实例化 `chromadb.PersistentClient`（持久化在 `my_chroma_data/`）+ `OpenAI` 客户端（走 DashScope 兼容接口） |
| ③ | `app.py` 顶层 | `app = Flask(__name__)`、设置 `secret_key`、`UPLOAD_FOLDER='uploads'`、从 `uploads/` 找第一个文件作为默认 `collection_name` |
| ④ | `app.py` 末尾 | `app.run(debug=True, port=5001)` 开始监听 :5001 |

> 注意：因为 `chroma.py` 模块级就要 `OpenAI(...)` 客户端，所以 `DASHSCOPE_API_KEY` 必须在启动前就设在环境变量里。

---

## 2. 阶段 1：浏览器加载聊天首页

用户访问 `http://127.0.0.1:5001/` → `app.py#chat()` 返回 `chat.html`。

HTML 加载完毕后 **并行** 拉三个接口：

| 请求 | 接口 | 返回什么 |
| --- | --- | --- |
| `GET /documents/` | `app.py#documents()` | `[{'name', 'size_kb', 'uploaded_at'}, ...] + current` |
| `GET /collection/` | `app.py#collection()` GET 分支 | `{name_list: [...], collection_name: "..."}` |
| `GET /sessions/` | `app.py#sessions()` | 所有会话摘要（按 `updated_at` 倒序） |

三个接口彼此独立，浏览器用 `Promise.all` 之类的并行触发，互不阻塞。

---

## 3. 阶段 2：文档上传流程

触发点有两个，效果一样：

- **A. 在 `chat.html` 左侧拖拽/点击上传** → `fetch('/document_upload/', { method: 'POST', body: FormData })`
- **B. 访问 `/document_upload/` 专页** → `xhr.send(formData)`

```
POST /document_upload/
      │
      ▼  app.py#document_upload()
      ① 校验 'file' 在 request.files           (400)
      ② 校验 file.filename 不为空              (400)
      ③ allowed_file() 检查扩展名 (.docx/.pdf)  (400)
      ④ file.save('uploads/<name>')            ← 落盘
      ⑤ 备份旧 collection_name，覆写为新文件名
      │
      ▼  rag.py#save_to_db(filepath, collection_name)
      │
      │   ▲ @to_pinyin 装饰器：把 "人事管理流程.docx" → "renshiguanliliuchengdocx"
      │
      ├─ if .docx:
      │     docx_content = parse_docx(filepath)             ← 工具 1
      │     chunks       = structure_chunk(content, split_level=3)   ← 工具 2
      │     documents    = [c['text'] for c in chunks]
      │
      └─ db.add_documents(documents, collection_name=pinyin)   ← 工具 3
              │
              ├─ get_or_create_collection(name, cosine)
              ├─ get_embeddings(documents)        批量调 DashScope embedding
              └─ collection.add(ids, docs, embs)  写入向量库
      │
      ▼
      返回 {'code': 200/400, 'msg': '...'}
      ├─ 成功 → redirect 回上传页（前端 reload，列表更新）
      └─ 失败 → 删除磁盘文件 + 还原 collection_name + 400 给前端
```

### 工具 1：`parse_docx.py#parse_docx(file_path)`

把 docx 读成 Markdown 文本。关键策略：**全文统一一个识别方式**（样式名 vs outlineLvl）。
- 文档里出现过任何标题样式 → 走样式名判断（老路径）
- 否则 → 改读 `w:outlineLvl`（救回"字体画标题"的文档）

### 工具 2：`structure_aware_chunking.py#structure_chunk(md_text, split_level=3)`

按标题层级切块：
1. `_build_tree` 把 Markdown 建成标题树
2. `_collect_roots` 选 level ≥ 3 的节点作为块起点 + 叶子单独成块
3. `_render_body` 把节点的"直接正文 + 子标题（含子正文）"渲染成文本
4. 超长（> 2000 字符）按段落二次切，单段超长就按长度硬切
5. 过短（< 20 字符）的块并入前一块（同一父级链下）

> 兜底：整篇文档一个标题都没有时，把根当唯一块，再走超长二次切。

### 工具 3：`chroma.py#add_documents(...)`

| 步骤 | 动作 |
| --- | --- |
| 1 | `get_or_create_collection(name, hnsw: cosine)` |
| 2 | `get_embeddings(documents)` 分批（每批 20 条）调 DashScope embedding 接口 |
| 3 | `collection.add(ids=[uuid...], documents=..., embeddings=...)` |

---

## 4. 阶段 3：用户提问（RAG 核心链路）

```
用户在 chat.html 输入框敲字，按 Enter：
      │
      ▼  chat.html sendMessage()
      ① addMessage(text, true) —— 立即在右侧画气泡（乐观 UI）
      ② showTyping()            —— 显示三点动画
      ③ fetch('/chat/', { method: 'POST',
                            body: { message, session_id } })
      │
      ▼  app.py#chat()
      ① message = request.json['message']
      ② session = chat_store.load_session(session_id) or create_session(collection_name)
      ③ chat_store.add_message(session, 'user', message)   ← 用户问题落盘
      │
      ▼  rag.py#rag_chat(question, collection_name, top_k=5, history)
      │
      │   ▲ @to_pinyin 装饰器处理中文 collection_name
      │
      ├── 第 1 步：db.query(question, collection, top_k=5)
      │              │
      │              ├─ get_or_create_collection(name, cosine)
      │              ├─ get_embeddings(question) — 把问题也转成向量
      │              └─ collection.query(query_embeddings, n_results=5)
      │              → retrieved_docs
      │
      ├── 第 2 步：构造 Prompt
      │     info        = '\n'.join(retrieved_docs)
      │     history_text = history[-6:] 拼成 "用户：…\\n助手：…"
      │     prompt      = f"""
      │                    你是专业问答助手。请依据下述已知信息回答。
      │                    [历史对话] {history_text}
      │                    [已知信息] {info}
      │                    [用户问题] {question}
      │                    """
      │
      ├── 第 3 步：call_qwen(prompt)
      │              │
      │              ▼  function_tools.py#call_qwen
      │                  client = OpenAI(api_key=..., base_url=...dashscope...)
      │                  response = client.chat.completions.create(
      │                      model="qwen3.8-flash",
      │                      messages=[{"role":"user","content":prompt}],
      │                      temperature=0,
      │                  )
      │                  return response.choices[0].message.content
      │
      ▼
      ④ chat_store.add_message(session, 'assistant', response,
                               sources=search_results)
         ← AI 回答 + 检索片段一起入盘
      ⑤ 返回 JSON：
         { 'response': 答案,
           'search_results': [chunk1, chunk2, ...],
           'session_id': 'a1b2c3...' }
```

### 前端如何消化响应

```
chat.html addMessage(text, isUser=false, search_results)
   ├── 画 AI 头像 + 气泡 + 当前时间
   ├── 在气泡末尾追加 <原始文档(N)> 折叠按钮
   │       └── 点击展开每条 chunk（document.querySelectorAll('.source-item')）
   ├── 缓存 currentSessionId
   └── loadSessions() —— 刷新右侧历史列表（高亮当前会话）
```

---

## 5. 多轮连续性是如何实现的

| 时刻 | 前端发的 `session_id` | 后端做了什么 |
| --- | --- | --- |
| 第一条消息 | `null` | `chat_store.create_session()` → 内存 dict（**不落盘**） |
| 第一条消息 add_message 后 | — | 会话首次落盘到 `chat_history/<id>.json` |
| 后续消息 | 上一次返回的 `id` | `chat_store.load_session(id)` 读回内存 |

**`history` 字段取什么：** `session['messages'][:-1]`，**且只截取最近 6 条**。
6 条 ≈ 3 轮问答：覆盖上下文，又不至于 prompt 过长。

---

## 6. 会话管理

| 接口 | 方法 | 内部函数 |
| --- | --- | --- |
| `/sessions/` | GET | `chat_store.list_sessions()` —— 倒序 + 不含消息正文 |
| `/sessions/<id>/` | GET | `chat_store.load_session(id)` —— 完整会话 |
| `/sessions/<id>/` | DELETE | `chat_store.delete_session(id)` —— 删本地 JSON |

> `load_session` 和 `delete_session` 都会做 **`isalnum()` 校验**，挡住 `../../` 这类路径穿越攻击。

---

## 7. 切换知识库

```
用户在下拉框选另一份文档
   │
   ▼  chat.html
   fetch('/collection/', { method: 'POST',
       body: { collection_name: 选中值 } })
   clearConversation()    ← 因为旧对话属于上一个文档
      │
      ▼  app.py#collection() POST
      collection_name = new_collection   ← 改全局
      redirect('/chat/')
```

之后所有 `/chat/` 的请求都用新 `collection_name` 做向量检索。

---

## 8. 关键设计点速查

| 为什么 | 答案 |
| --- | --- |
| 为什么 collection_name 要过 `@to_pinyin`？ | chromadb 对集合名严格要求 `[a-zA-Z0-9._-]`，而我们用中文文件名当名字 |
| 为什么多轮对话只截取最近 6 条历史？ | 防止 prompt 过长导致 token 浪费 & 响应慢，6 条 ≈ 3 轮足够上下文 |
| 为什么 `create_session` 不立即落盘？ | 懒落盘：磁盘上不应该出现"没有任何提问"的空会话 |
| 为什么 `call_qwen` 传完整 prompt 而不是分 system/user？ | 简单可控、易调试 |
| 为什么 `db.add_documents` 用 add 而不是 upsert？ | 每个 chunk 都生成新 uuid —— 简单；缺点是同一文档多次上传会留旧数据 |
| 为什么上传失败要回滚 `collection_name`？ | 否则下次提问在空集合里检索，必然查不到 |
| 为什么 `load_session` 做 `isalnum()`？ | 防 `../../` 路径穿越，避免读到项目外的文件或删除外部文件 |

---

## 9. 数据落盘点速查

| 目录 / 文件 | 用途 | 何时写入 |
| --- | --- | --- |
| `uploads/` | 原始 .docx / .pdf | 用户上传时 `file.save()` |
| `my_chroma_data/` | 向量库持久化 | `add_documents()` 时 |
| `chat_history/<id>.json` | 会话记录 | 第一次 `add_message` 时首次落盘，后续每次都覆盖写 |
