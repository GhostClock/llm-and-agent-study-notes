"""
================================================================================
Web应用入口文件 (app.py) — 详细注释版

【模块定位】
    本文件是整个 Naive RAG 智能问答系统的 Web 入口，
    基于 Flask 框架搭建，对外提供文档上传、智能问答、会话管理、文档切换等
    HTTP 接口。

【整体调用关系（自上而下）】
    浏览器
       │
       ▼
    Flask 路由（本文件里以 @app.route 装饰的函数）
       │
       ├──> rag.py 里的 save_to_db()   —— 文档解析、向量化、入库
       ├──> rag.py 里的 rag_chat()     —— 多轮问答（含检索 + LLM 生成）
       └──> tools/chat_store.py        —— 会话持久化（落盘到 chat_history/）

【运行方式】
    $ python app.py
    然后在浏览器访问 http://127.0.0.1:5001

【注意事项】
    1. 本文件会执行：from rag import *  —— 间接触发 chroma 客户端的初始化，
       所以运行前需要安装好 requirements.txt 里的依赖。
    2. 所有路由都返回 JSON 或渲染后的 HTML，但前端通过 XHR 提交的请求
       （如 /document_upload/ 的 POST）必须以 4xx/5xx 状态码表示失败，
       否则浏览器无法识别为错误。
================================================================================
"""

# =============================================================================
# 一、依赖导入
# =============================================================================

import os          # 提供与操作系统交互的能力：路径拼接、文件夹创建、文件删除等
import time        # 用于把上传时间戳格式化为人类可读的字符串（YYYY-MM-DD HH:MM）

# 从 Flask 框架导入需要用到的工具：
#   Flask         —— Flask 应用对象本身
#   render_template —— 把模板文件（templates/*.html）渲染成 HTML 返回给浏览器
#   request       —— 封装了当前 HTTP 请求，可拿到 URL、参数、表单、JSON body 等
#   flash         —— 在 session 里存一条提示，常配合模板里的 get_flashed_messages() 使用
#   redirect      —— 让浏览器跳转到一个新的 URL
#   jsonify       —— 把 Python dict 转成 JSON 响应返回给前端
from flask import Flask, render_template, request, flash, redirect, jsonify

# 导入 RAG 业务逻辑层：
#   save_to_db —— 把上传的文档解析、切分、向量化、入库
#   rag_chat   —— 检索增强生成的问答函数
#   这些函数具体实现在同目录下的 rag.py
from rag import *

# 导入会话存储模块（自己实现的本地 JSON 持久化）：
#   chat_store.create_session / load_session / list_sessions / add_message / delete_session
from tools import chat_store   # 多轮会话的本地文件存储（chat_history/ 文件夹）


# =============================================================================
# 二、初始化 Flask 应用 & 全局配置
# =============================================================================

# 创建一个 Flask 应用对象；
# __name__ 表示当前模块名，Flask 会用它定位 templates/、static/ 等目录
app = Flask(__name__)

# secret_key 是 Flask session 的加密密钥，flash() 内部依赖 session。
# 如果不设置，第一次调用 flash() 就会抛：
#   RuntimeError: The session is unavailable because no secret key was set.
# 这里从环境变量读取；环境变量没设置时给一个默认值（仅用于开发环境）。
# 上线前务必通过环境变量注入一个不可猜测的强随机串。
app.secret_key = os.getenv('FLASK_SECRET_KEY', 'naiverag-dev-secret-key')


# -----------------------------------------------------------------------------
# 2.1 文件上传目录配置
# -----------------------------------------------------------------------------

# 用户上传的 docx/pdf 先存到这里，再交给 rag.py 解析入库。
UPLOAD_FOLDER = 'uploads'

# 如果文件夹不存在就创建（exist_ok=True 的等价写法，避免并发/重复创建报错）。
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

# 把上传目录告诉 Flask，方便后续在文件保存等场景里通过 app.config 读取。
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER


# -----------------------------------------------------------------------------
# 2.2 允许上传的文件类型（白名单）
# -----------------------------------------------------------------------------

# 使用 set 是因为后面要做 in 判断，set 的查找是 O(1)。
ALLOWED_EXTENSIONS = {'docx', 'pdf'}


def allowed_file(filename):
    """
    判断一个文件名是否属于白名单内的扩展名。
    这里按扩展名过滤是为了避免用户上传任意类型的文件带来的安全风险
    （例如 .exe、.py、.html 等会被浏览器执行或解析的敏感文件）。

    参数:
        filename (str): 浏览器上传的原始文件名

    返回:
        bool: True 表示允许上传，False 表示禁止

    关键实现细节:
        先判断 '.' 是否在 filename 里，否则 rsplit('.', 1)[1] 在没有点号的
        文件名上（如 README）会取不到下标而抛 IndexError，导致 500 异常。
    """
    # 没有 '.' 就直接判 False（README 这种没扩展名的文件一律拒绝）
    if '.' not in filename:
        return False
    # 从右往左按第一个点切分，取最后一段作为扩展名，再统一转小写比较
    # （大小写不敏感，避免 .DOCX 这种大写扩展名漏进来）
    extension = filename.rsplit('.', 1)[1].lower()
    return extension in ALLOWED_EXTENSIONS


# -----------------------------------------------------------------------------
# 2.3 当前使用的知识库（collection）
# -----------------------------------------------------------------------------

# 在向量数据库（chroma）里，每一个上传的文档对应一个 collection；
# 用户后续提问时只在这个 collection 内做相似度检索。
# 默认值：collection_name（与 chroma 集合名同名，仅占位，启动时通常会被覆盖）
collection_name = 'collection_name'

# 启动时如果发现 uploads/ 目录里已经有上传过的文档，
# 就取文件名清单的第一个作为默认集合名 —— 这样服务重启后
# 用户不用再重新选择当前知识库。
name_list = os.listdir(UPLOAD_FOLDER)
if name_list:
    collection_name = name_list[0]


# =============================================================================
# 三、路由（URL → 处理函数 的映射）
# =============================================================================
# Flask 用装饰器 @app.route() 把一个 URL 路径绑定到一个 Python 函数；
# 当用户访问该 URL，Flask 就会调用对应函数。
# 路由可以同时声明允许的 HTTP 方法（methods），未声明的方法 Flask 会返回 405。

# -----------------------------------------------------------------------------
# 路由 1：文档上传
# -----------------------------------------------------------------------------
@app.route('/document_upload/', methods=['GET', 'POST'])
def document_upload():
    """
    处理文档上传请求。设计为同时支持 GET 与 POST：
        - GET  : 浏览器打开上传页面时进入这里，直接渲染 HTML。
        - POST : 前端通过 fetch/XHR 上传文件时进入这里，负责校验 + 保存 + 入库。

    入参（POST 时）：
        request.files['file'] —— 表单字段名 'file' 对应的文件对象

    返回：
        - GET 时返回渲染好的 HTML 页面；
        - POST 成功时重定向回当前页（让前端重新加载文档列表）；
        - POST 失败时返回 JSON 错误（前端用 XHR 提交，约定非 2xx 即失败）。
    """

    # 情况 1：用户访问上传页面（GET）
    if request.method == 'GET':
        # 渲染 templates/document_upload.html 并返回给浏览器
        return render_template('document_upload.html')

    # 情况 2：用户提交文件（POST）
    if request.method == 'POST':

        # global 声明下面读写的 collection_name 是模块级全局变量，
        # 否则会被解释为局部变量，赋值时会抛 UnboundLocalError
        global collection_name

        # ---- 步骤 1：检查请求里是否真的带了 file 字段 ----
        # 表单里 name="file" 的 input 对应这里；如果前端忘了加这个字段，
        # request.files 里就不会有 'file' 这个 key。
        if 'file' not in request.files:
            flash('没有选择文件')
            # 同步返回 400：前端用 XHR 提交，只有非 2xx 状态码才会触发它的失败分支
            return jsonify({'error': '没有选择文件'}), 400

        # ---- 步骤 2：检查文件名是否为空 ----
        # 浏览器在某些情况下（例如没勾选任何文件就提交）会发送一个空文件名，
        # 此时仍然能拿到 file 对象，但 .filename 是空串。
        file = request.files['file']
        if file.filename == '':
            flash('没有选择文件')
            return jsonify({'error': '没有选择文件'}), 400

        # ---- 步骤 3：白名单校验 + 保存文件到磁盘 ----
        if file and allowed_file(file.filename):

            filename = file.filename
            print("接收到文件:", filename)  # 控制台日志，方便排错

            # 用 os.path.join 而不是字符串拼接，跨平台更安全
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            print("保存路径:", file_path)

            # 把上传的文件保存到磁盘；save() 是 werkzeug FileStorage 提供的方法
            file.save(file_path)

            # ---- 步骤 4：解析 + 切分 + 向量化 + 入库 ----
            # 先记下原来的集合名，万一解析失败要还原，避免切到一个空集合
            old_collection_name = collection_name
            collection_name = filename  # 新文件上传后就以它的名字作为当前知识库

            # 调用 rag.py 里的入库函数；
            # 返回约定：{'code': 200/400, 'msg': '...'}（200 成功，4xx 失败）
            result = save_to_db(file_path, collection_name=collection_name)

            # 解析失败回滚：把文件删掉，把集合名还原回上传前的样子
            if result.get('code') != 200:
                if os.path.exists(file_path):
                    os.remove(file_path)
                collection_name = old_collection_name
                print(f"上传失败已回滚: {result.get('msg')}")
                return jsonify({'error': result.get('msg', '解析失败')}), 400

            print(f"文档已存入向量数据库，集合名称: {collection_name}")

            # 完成后重定向回上传页（浏览器会重新加载，左侧文档列表也会更新）
            return redirect(request.url)

        # 走到这里说明扩展名不在白名单内 —— 显式告诉用户不要静默忽略
        allowed = '/'.join(sorted(ALLOWED_EXTENSIONS))
        flash(f'不支持的文件类型，仅支持: {allowed}')
        return jsonify({'error': f'不支持的文件类型，仅支持: {allowed}'}), 400

    # 兜底：其他方法返回上传页面（实际上 Flask 在 method 未注册时就会返回 405）
    else:
        return render_template('document_upload.html')


# -----------------------------------------------------------------------------
# 路由 2：聊天（首页）
# -----------------------------------------------------------------------------
@app.route('/')                       # 根路径 /
@app.route('/chat/', methods=['GET', 'POST'])   # 也支持 /chat/
def chat():
    """
    聊天页面：既负责渲染聊天界面，也是接收用户提问的接口。

    行为约定：
        - GET：渲染 templates/chat.html（含左右侧栏、输入框、历史面板）。
        - POST：接收前端 fetch 发来的 JSON，把问题交给 RAG，拿到答案后
                把会话记入 chat_store，并连同检索片段一起返回给前端。
    """

    # 情况 1：GET —— 用户访问聊天首页
    if request.method == 'GET':
        return render_template('chat.html')

    # 情况 2：POST —— 用户发来了一条提问
    elif request.method == 'POST':

        # request.json 是前端 fetch 通过 application/json 传来的请求体（字典）
        # .get('message') 取 'message' 字段；缺字段返回 None
        message = request.json.get('message')           # 用户输入的提问文本
        session_id = request.json.get('session_id')     # 前端带来的会话 ID（可选）
        print("用户提问:", message, "| 会话:", session_id)

        # 提问不能为空 —— 否则 AI 没法检索也没法回答
        if message:

            # ---- 步骤 1：会话生命周期管理 ----
            # 前端如果带了 session_id，就尝试加载；加载不到（说明是新会话）
            # 就基于当前 collection_name 创建一个新的。
            # 注意：新建的会话只在内存里，**还没有写到磁盘**，
            # 等用户真的发一条消息时才会首次落盘（见 add_message）。
            session = chat_store.load_session(session_id) if session_id else None
            if session is None:
                session = chat_store.create_session(collection_name)
            session_id = session['id']

            # ---- 步骤 2：把用户提问写入会话 ----
            session = chat_store.add_message(session, 'user', message)

            # ---- 步骤 3：执行 RAG 检索 + 生成 ----
            #  history 只传刚入会话之前的消息 —— 也就是「这条提问之前的历史」，
            #  避免把当前提问重复喂给模型。
            response, search_results = rag_chat(
                question=message,
                collection_name=session['collection_name'],
                top_k=5,
                history=session['messages'][:-1]
            )

            # ---- 步骤 4：把 AI 回答 + 检索片段一起写回会话 ----
            #  这样下次点击这条历史记录时，能完整回显当时引用的文档片段。
            session = chat_store.add_message(
                session, 'assistant', response, sources=search_results
            )

            print('AI回答:', response)

            # ---- 步骤 5：把结果返回给前端 ----
            return jsonify({
                'response': response,             # AI 生成的回答文本
                'search_results': search_results,  # 检索到的原始片段（前端会折叠展示）
                'session_id': session_id           # 会话 ID（前端下次再带来，方便串联多轮）
            })

        else:
            # 没有 message 字段 —— 视为非法请求
            return jsonify({'error': '请输入问题'}), 400


# -----------------------------------------------------------------------------
# 路由 3：知识库（collection）切换
# -----------------------------------------------------------------------------
@app.route('/collection/', methods=['GET', 'POST'])
def collection():
    """
    管理 / 切换当前使用的文档（collection）。

        - GET：返回 uploads/ 目录里所有文档名 + 当前使用的文档。
        - POST：把当前文档切换为前端指定的新名字。
    """
    # 声明使用模块级全局变量，否则下面赋值会变成局部变量
    global collection_name

    # 情况 1：GET —— 前端想要拉取最新的文档列表
    if request.method == 'GET':
        # 实时读一次 uploads/（可能刚好有人刚上传过）
        name_list = os.listdir(UPLOAD_FOLDER)

        # 返回列表 + 当前选中的文档；没有上传过也返回空列表，前端会显示空状态
        if name_list:
            return {
                'name_list': name_list,
                'collection_name': collection_name
            }
        return {
            'name_list': [],
            'collection_name': collection_name
        }

    # 情况 2：POST —— 前端请求切换到另一个文档
    elif request.method == 'POST':
        # 取前端送来的 'collection_name' 字段
        new_collection = request.json.get('collection_name')
        # 直接覆盖全局变量 —— 之后所有 /chat/ 请求都会用新的 collection
        collection_name = new_collection
        print('已切换到文档:', collection_name)
        # 重定向回聊天页，让前端重新发起请求
        return redirect('/chat/')

    # 其他方法
    return redirect(request.url)


# -----------------------------------------------------------------------------
# 路由 4：已上传文档列表（左侧下方展示用）
# -----------------------------------------------------------------------------
@app.route('/documents/', methods=['GET'])
def documents():
    """
    读取 uploads/ 目录，给前端返回每份文档的元信息（名称、大小、上传时间）
    + 当前选中的文档名。
    前端拿到后会画一个"已上传文档"列表，并把当前选中的高亮。
    """
    docs = []
    for name in os.listdir(UPLOAD_FOLDER):
        file_path = os.path.join(UPLOAD_FOLDER, name)

        # 只统计「真实文件」+ 扩展名在白名单内的项；
        # 这样目录里如果残留一些 .DS_Store 之类的隐藏文件也不会干扰前端。
        if not os.path.isfile(file_path) or not allowed_file(name):
            continue

        # os.stat() 拿到文件的元数据；st_size 是字节，st_mtime 是最后修改时间
        stat = os.stat(file_path)
        docs.append({
            'name': name,
            'size_kb': round(stat.st_size / 1024, 1),  # 字节转 KB，保留 1 位小数
            'uploaded_at': time.strftime(               # 时间戳格式化为可读字符串
                '%Y-%m-%d %H:%M', time.localtime(stat.st_mtime)
            ),
        })

    return jsonify({'documents': docs, 'current': collection_name})


# -----------------------------------------------------------------------------
# 路由 5：会话历史（右侧面板的数据来源）
# -----------------------------------------------------------------------------
@app.route('/sessions/', methods=['GET'])
def sessions():
    """
    返回所有会话的摘要列表，按最后更新时间倒序。
    每条摘要只包含标题、关联文档、时间戳、消息数量等轻量字段，
    不包含完整消息内容（完整内容在下一个接口按需读取）。
    """
    return jsonify({'sessions': chat_store.list_sessions()})


@app.route('/sessions/<session_id>/', methods=['GET'])
def session_detail(session_id):
    """
    按 ID 获取单个会话的完整记录（含全部消息及检索片段）。
    用户在右侧历史面板点击某条历史时，前端会调这个接口来回显当时的对话。
    """
    session = chat_store.load_session(session_id)
    # 会话不存在 —— 返回 404
    if session is None:
        return jsonify({'error': '会话不存在'}), 404
    # 否则把整个会话 dict 直接转成 JSON 返回
    return jsonify(session)


@app.route('/sessions/<session_id>/', methods=['DELETE'])
def session_delete(session_id):
    """
    删除某个会话（同时把本地 JSON 记录文件一并删掉）。
    前端通过 DELETE 方法调用。
    """
    ok = chat_store.delete_session(session_id)
    if not ok:
        return jsonify({'error': '会话不存在'}), 404
    return jsonify({'msg': '会话已删除'})


# =============================================================================
# 四、启动 Flask 开发服务器
# =============================================================================

if __name__ == '__main__':
    """
    只有直接运行这个文件（python app.py）才会执行下面的代码；
    被别的模块 import 时不会执行 —— 这是一个常见的 Python 习惯用法。

    debug=True 的副作用：
      - 代码改动后服务器自动重启；
      - 出错时展示详细的 traceback（方便开发，但**生产环境千万别开**）。
    port=5001 而不是 5000 是为了避免和 macOS 系统服务冲突。
    """
    app.run(debug=True, port=5001)
    # 启动后浏览器访问 http://127.0.0.1:5001 即可
