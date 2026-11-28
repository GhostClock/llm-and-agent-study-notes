"""
================================================================================
程序执行流程图 (EXECUTION_FLOW.md) — 详细注释版

这不是一份代码文件，而是整个 Naive RAG 系统从"启动"到"问答"再到"切换知识库"
的端到端流程文档，方便快速回顾各模块是如何串联起来的。

【整体流程视图】

        ┌───────────────────────────────────────────────────────────────┐
        │                    浏览器 (用户界面)                          │
        │   ┌────────────┐                  ┌─────────────────┐        │
        │   │ chat.html  │                  │document_upload  │        │
        │   └────────────┘                  └─────────────────┘        │
        └─────┬──────────────────┬─────────────────────┬───────────────┘
              │ GET /            │ POST /             │ POST
              │ GET /documents/  │ document_upload/   │ /chat/
              ▼                  ▼                     ▼
        ┌───────────────────────────────────────────────────────────────┐
        │                       app.py (Flask)                          │
        │                                                               │
        │   /                    /chat/             /document_upload/   │
        │   └──> render chat.html                  └──> save_to_db      │
        │                                                               │
        │   /documents/    /sessions/      /collection/                 │
        │   └──> 列出文档  └──> 列出/读写    └──> 切换知识库             │
        └─────┬──────────────────┬─────────────────┬─────────────────────┘
              │                  │                 │
              │                  ▼                 ▼
              │         ┌────────────────┐  ┌─────────────┐
              │         │ chat_store.py  │  │   rag.py    │
              │         └────────────────┘  └──────┬──────┘
              │                                   │
              │                                   ├──> parse_docx.py
              │                                   │      (docx → markdown)
              │                                   │
              │                                   ├──> structure_aware_chunking.py
              │                                   │      (markdown → chunks)
              │                                   │
              │                                   ├──> chroma.py
              │                                   │      (embed + 入库 / 检索)
              │                                   │
              │                                   └──> function_tools.py
              │                                          (装饰器 + call_qwen)
              ▼
        ┌─────────────┐
        │ DashScope   │  ← API Key 在 .env 里
        │ (Qwen+Emb)  │
        └─────────────┘

【数据落盘点】
    uploads/             —— 用户上传的原始 .docx 文件
    my_chroma_data/      —— 向量数据库持久化（chroma）
    chat_history/*.json  —— 会话记录（每个会话一个 JSON 文件）
================================================================================
"""

# =============================================================================
# 一、阶段 0：服务启动（执行顺序自上而下）
# =============================================================================

"""
伪代码描述启动流程：

    if __name__ == '__main__':
        # 1. models.py 顶层执行 load_dotenv() —— 加载 .env 到 os.environ
        # 2. chroma.py 顶层执行 db = MyVectorDBConnector()
        #    - chromadb.PersistentClient(path="my_chroma_data")    ← 客户端就绪
        #    - OpenAI(api_key=os.getenv("DASHSCOPE_API_KEY"),
        #             base_url="...dashscope.aliyuncs.com/...")    ← LLM 客户端就绪
        # 3. app.py 顶部执行：
        #    - app = Flask(__name__)
        #    - app.secret_key = ...                                ← flash 依赖
        #    - 创建 uploads/                                       ← 不存在则建
        #    - ALLOWED_EXTENSIONS = {'docx', 'pdf'}                ← 白名单
        #    - 从 uploads/ 读出第一个文件名作为 collection_name    ← 默认知识库
        # 4. 开始监听 :5001
        #    app.run(debug=True, port=5001)
"""

# =============================================================================
# 二、阶段 1：浏览器打开聊天首页（GET / 或 /chat/）
# =============================================================================

"""
GET /  或者  GET /chat/
    │
    └──> chat() 函数
            └──> render_template('chat.html')  ← 把模板 HTML 发给浏览器

浏览器拿到 HTML 后会立即并行发起三个 XHR / fetch 请求：

    GET /documents/     → 拉已上传文档列表（画在左侧）
    GET /collection/    → 拉可用知识库（下拉框）
    GET /sessions/      → 拉历史会话列表（右侧面板）

这三个接口完全独立，所以浏览器用 Promise.all 并行触发，互相不阻塞。
"""

# =============================================================================
# 三、阶段 2：文档上传流程
# =============================================================================

"""
用户操作（两种路径）：
    A. 在 chat.html 左侧拖拽/选择文件
    B. 访问 /document_upload/ 用专页上传

任一路径都走同一个接口：

    POST /document_upload/
        body: multipart/form-data, field name='file'

    app.py#document_upload() 处理：
        ├── 1. 校验 'file' 是否在 request.files         ← 没传 → 400
        ├── 2. 校验 file.filename != ''                 ← 空文件名 → 400
        ├── 3. allowed_file() 检查扩展名                ← 不在白名单 → 400
        ├── 4. file.save(os.path.join('uploads', name)) ← 落盘到 uploads/
        ├── 5. 备份 old_collection_name, 把 collection_name = filename
        │
        ▼
        rag.py#save_to_db(filepath, collection_name)
            │
            ├─ 先经过 @to_pinyin 装饰器：
            │    collection_name = 中文名 → 拼音 + 清洗（合法集合名）
            │
            ├── if .docx:
            │       docx_content = parse_docx(filepath)
            │                          │
            │                          ▼ tools/parse_docx.py
            │                            1. python-docx 打开文档
            │                            2. iter_blocks() 按文档顺序遍历 段落/表格
            │                            3. 决定策略：
            │                                 - 有标题样式 → 按 style.name 判断
            │                                 - 全无标题样式 → 改读 w:outlineLvl
            │                            4. 输出 Markdown 文本
            │
            │       chunks = structure_chunk(docx_content, split_level=3)
            │                          │
            │                          ▼ tools/structure_aware_chunking.py
            │                            1. _build_tree(md_text) → 标题树
            │                            2. _collect_roots(tree, 3) → 块起点
            │                            3. _render_body(node) → 块文本
            │                            4. _make_chunk(header, body) → dict
            │                            5. 超长按段落二次切（> max_len=2000）
            │                            6. 过短块合并（< min_len=20）
            │
            │       documents = [chunk['text'] for chunk in chunks]
            │
            ▼ if not documents:
                return {'code': 400, 'msg': '解析失败...'}  ← 回滚文件 + collection_name
              else:
                db.add_documents(documents, collection_name=pinyin_name)
                              │
                              ▼ tools/chroma.py
                                1. chroma_client.get_or_create_collection(name)
                                2. documents → get_embeddings() 批量向量化
                                    - 调用 dashscope embeddings 接口
                                    - 每批 batch_size=20 条
                                3. collection.add(ids, documents, embeddings)
                return {'code': 200, 'msg': 'success'}

        └── 6. 返回 redirect(request.url)  ← 前端刷新，刷新文档列表
"""

# =============================================================================
# 四、阶段 3：多轮问答流程（核心交互）
# =============================================================================

"""
用户在 chat.html 输入框敲字，按 Enter / 点 ➤：

    sendMessage() in chat.html
        ├── 1. 立即把用户问题画到右侧（不等待）
        ├── 2. showTyping() 显示三点动画
        │
        ▼
    fetch('/chat/', {
        method: 'POST',
        body: JSON.stringify({
            message: "用户问题",
            session_id: currentSessionId   // 首次为 null
        })
    })

        ▼
    app.py#chat() 路由处理：
        ├── 1. 取 message、session_id
        ├── 2. chat_store.load_session(session_id) or create_session(...)
        │    → 内存里得到一个 dict；新建会话只在内存，不落盘
        ├── 3. chat_store.add_message(session, 'user', message)
        │    → 这一步才第一次落盘到 chat_history/<id>.json
        │
        ▼
        rag.py#rag_chat(question, collection_name, top_k=5, history)
            │
            ├─ 先过 @to_pinyin 装饰器，把 collection_name 转拼音
            │
            ├── 第 1 步：db.query(question, collection_name, top_k=5)
            │              │
            │              ▼ tools/chroma.py
            │                1. get_or_create_collection(name)
            │                2. question → get_embeddings() 转问题向量
            │                3. collection.query(query_embeddings, n_results)
            │                → 返回 {'documents':[[chunk1, chunk2, ...]]}
            │
            ├── 第 2 步：构造 Prompt
            │    info        = '\n'.join(retrieved_docs)
            │    history_text = 把 history[-6:] 拼成 "用户：..."、"助手：..."
            │    prompt      = f"你是一个专业的企业知识库问答助手。...{info}{history}{q}"
            │
            ├── 第 3 步：call_qwen(prompt)
            │              │
            │              ▼ tools/function_tools.py
            │                client.chat.completions.create(
            │                    model="qwen3.8-flash",
            │                    messages=[{"role": "user", "content": prompt}],
            │                    temperature=0
            │                )
            │                → 返回 response.choices[0].message.content
            │
            ▼
        ├── 4. chat_store.add_message(session, 'assistant', response, sources=search_results)
        │    → 完整会话覆盖写回 chat_history/<id>.json
        │    → 第一次 user 消息时还把会话 title 设为前 20 字
        │
        ▼
    返回 JSON:
        {
          'response':       'AI 回答',
          'search_results': ['引用片段1', '引用片段2', ...],
          'session_id':     'a1b2c3d4e5f6'
        }

前端响应：
    addMessage(text, isUser=false, search_results)
        ├── 画 AI 头像 + 气泡 + 当前时间
        ├── 在气泡末尾追加"原始文档(N)"折叠按钮
        │   └── 点击后展开各 chunk（用于追溯 AI 答案的依据）
        ├── 缓存 currentSessionId（下次继续带上）
        └── loadSessions() 刷新右侧历史列表（高亮当前会话）
"""

# =============================================================================
# 五、阶段 4：多轮对话的连续性是怎么保证的
# =============================================================================

"""
每次提交问题时，前端都带 session_id：

    第一条问题：  session_id = null                  → 后端 create_session + 入盘
    第二条问题：  session_id = "a1b2c3d4e5f6"        → 后端 load_session

prompt 的 history 字段是什么：

    session['messages']   # 当前会话里所有消息（不含刚加的那条 user）
        │                  ↑ add_message 之后这行就更新了
        └──> [-6:]         # 只取最近 6 条
              │
              ▼
         "用户：xxx\\n助手：yyy\\n用户：aaa\\n助手：bbb..."

这样模型既知道对话怎么发展，又不会被早期无关历史污染。
"""

# =============================================================================
# 六、阶段 5：会话管理流程
# =============================================================================

"""
GET    /sessions/                    → list_sessions()       ← 列表（按 updated_at 倒序）
GET    /sessions/<id>/               → load_session(<id>)     ← 详情（含全部消息）
DELETE /sessions/<id>/               → delete_session(<id>)   ← 删除文件

注意：
    load_session / delete_session 都会先做 isalnum() 校验，
    防止 ../../ 这种相对路径攻击（路径穿越）。
"""

# =============================================================================
# 七、阶段 6：切换知识库
# =============================================================================

"""
用户在下拉框选了另一个文档：

    collectionName.addEventListener('change', async () => {
        fetch('/collection/', { method: 'POST',
            body: JSON.stringify({ collection_name: 选中值 }) })
        clearConversation()          // 因为旧对话属于另一个文档
        loadDocuments()
    })

    app.py#collection() POST 处理：
        collection_name = new_collection       ← 修改全局变量
        redirect('/chat/')                     ← 回到聊天页（前端收到 302）

之后所有 /chat/ 请求都会用新的 collection_name 做向量检索。
"""

# =============================================================================
# 八、关键设计点速查
# =============================================================================

"""
【为什么 collection_name 要过 @to_pinyin 装饰器？】
    chromadb 对集合名有严格要求：
        长度 3-512；只允许 [a-zA-Z0-9._-]；首尾必须是字母数字。
    而我们用「中文文件名」当知识库名（如 人事管理流程.docx），
    必须翻译+清洗。装饰器在函数调用前处理，业务函数无需关心。

【为什么多轮对话只取最近 6 条历史？】
    - 多了 prompt 太长，token 消耗大、响应慢
    - 早期历史对当前轮问答通常已经无关
    - 6 条 ≈ 3 轮问答，刚好覆盖上下文

【为什么 chat_store.create_session 不立即落盘？】
    懒落盘：磁盘上不应该出现"没有任何提问"的空会话。
    直到第一条消息 add_message 时才写文件。
    —— 避免在切换 collection 时产生空会话残留。

【为什么给 call_qwen 传完整 prompt 而不是分 system/user？】
    - 简单可控：拼模板一目了然
    - 调试方便：print(prompt) 直接看到发给模型的内容
    - 如果以后想用 system 引导风格，改 models.py 一处即可

【为什么 db.add_documents 用 add 而不用 upsert？】
    - 当前每条 chunk 都生成新 uuid，重复 add 也会产生新条目
    - 优点：实现简单
    - 缺点：同一文件多次上传会留下旧 chunks（需要依赖外部清理）

【为什么文档上传失败要回滚 collection_name？】
    如果不还原，下一次提问会在一个"空集合"里检索 → 必然查不到答案。
"""

if __name__ == '__main__':
    # 这份文件不参与运行，只是给读者一份可执行的"伪代码索引"。
    pass
