"""
    ================================================================================
    Web应用入口文件 (app.py)

    【作用】
    这个文件是整个系统的"大门"，负责：
    1. 接收用户的网页请求
    2. 处理文档上传
    3. 处理用户提问
    4. 返回网页给浏览器

    【Flask是什么】
    Flask是一个用Python写的Web框架，可以帮助我们快速搭建网站。
    就像盖房子，Flask提供了地基和框架，我们只需要装修（写业务逻辑）就行。

    【如何运行】
    在命令行输入: python app.py
    然后打开浏览器访问: http://127.0.0.1:5001
    ================================================================================
"""

# 导入需要的工具
# Flask: Web框架的核心
#   render_template: 渲染HTML页面
#   request: 获取用户请求数据
#   flash: 显示提示信息
#   redirect: 页面跳转
#   jsonify: 返回JSON数据
import os      # 文件/文件夹操作（显式导入，不再依赖 rag.py 的通配导入）
import time    # 格式化文档上传时间

from flask import Flask, render_template, request, flash, redirect, jsonify
from rag import *
from tools import chat_store   # 多轮会话的本地文件存储（chat_history/ 文件夹）

# =============================================================================
# 第一步：创建Flask应用对象
# =============================================================================
app = Flask(__name__)

# 【必须设置】secret_key：flash() 依赖 session，而 session 依赖密钥。
#   不设置的话，任何一次 flash() 调用都会抛
#   RuntimeError: The session is unavailable because no secret key was set.
#   项目上线时请改成从环境变量读取，例如 os.getenv('FLASK_SECRET_KEY')
app.secret_key = os.getenv('FLASK_SECRET_KEY', 'naiverag-dev-secret-key')


# =============================================================================
# 第二步：配置文件上传功能
# =============================================================================
# UPLOAD_FOLDER: 上传的文件保存在哪个文件夹
# 这里设置为 'uploads'，表示文件会保存在项目目录下的uploads文件夹中
UPLOAD_FOLDER = 'uploads'

# 检查uploads文件夹是否存在，如果不存在就创建它
#   os.path.exists() 检查路径是否存在
#   os.makedirs() 创建文件夹
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

# 将上传文件夹的配置告诉Flask
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER


# =============================================================================
# 第三步：设置允许上传的文件类型
# =============================================================================
# ALLOWED_EXTENSIONS 是一个集合（set），存储允许的文件扩展名
# 目前只允许上传 .docx (Word文档)  文件
ALLOWED_EXTENSIONS = {'docx', 'pdf'}

# 检查文件是否允许上传
def allowed_file(filename):
    # 没有 '.' 说明文件名不带扩展名，直接判定不允许
    #   注意：不先判断的话，下面的 rsplit('.', 1)[1] 会因取不到下标而抛 IndexError -> 500
    if '.' not in filename:
        return False
    # 得到文件扩展名（从右边第一个点切开，转小写）
    extension = filename.rsplit('.', 1)[1].lower()
    # 检查扩展名是否在允许的集合中
    return extension in ALLOWED_EXTENSIONS


# =============================================================================
# 第四步：设置当前使用的知识库（集合）
# =============================================================================
# collection_name: 当前使用的知识库名称
#   在向量数据库中，每个上传的文件会对应创建一个集合
#   查询时会在当前集合中搜索相关内容
collection_name = 'collection_name'  # 默认集合名称为'collection_name'

# 检查uploads文件夹中是否已有上传的文档
#   os.listdir() 列出文件夹中的所有文件
name_list = os.listdir(UPLOAD_FOLDER)

# 如果有文件，就把第一个文件名作为当前集合名称
#   这样系统启动后会自动使用最新上传的文档
if name_list:
    collection_name = name_list[0]


# =============================================================================
# 第五步：定义路由（处理用户请求）
# =============================================================================
# @app.route() 是装饰器，用来定义URL路由
# 当用户访问某个网址时，Flask会调用对应的函数

# -----------------------------------------------------------------------------
# 路由1: 文档上传页面
# -----------------------------------------------------------------------------
@app.route('/document_upload/', methods=['GET', 'POST'])
def document_upload():
    """
    【功能】处理文档上传
    【请求方式】
        GET: 用户打开上传页面（浏览器输入网址）
        POST: 用户提交表单（点击上传按钮）
    【流程】
        1. GET请求 -> 显示上传页面
        2. POST请求 -> 接收文件 -> 保存文件 -> 存入向量数据库
    """
    
    # ====== 情况1: 用户打开页面 (GET请求) ======
    if request.method == 'GET':
        # render_template() 渲染HTML模板
        # document_upload.html 是模板文件名，在templates文件夹中
        return render_template('document_upload.html')
    
    # ====== 情况2: 用户提交文件 (POST请求) ======
    if request.method == 'POST':

        # global 关键字表示：下面读写的 collection_name 就是模块级的那一个全局变量
        global collection_name

        # --- 步骤1: 检查是否有文件被上传 ---
        # request.files 是一个字典，包含所有上传的文件
        # 'file' 是表单中文件输入框的name属性
        if 'file' not in request.files:
            flash('没有选择文件')  # 显示错误提示
            # 同时返回 400：上传页是用 XHR 提交的，只有非 200 状态码才会让前端弹出失败提示
            return jsonify({'error': '没有选择文件'}), 400
        
        # 获取上传的文件对象
        file = request.files['file']
        
        # --- 步骤2: 检查文件名是否为空 ---
        # 有时候浏览器会提交空文件（用户没选文件就点了上传）
        if file.filename == '':
            flash('没有选择文件')
            return jsonify({'error': '没有选择文件'}), 400
        
        # --- 步骤3: 检查文件类型并保存 ---
        # file 是文件对象
        # file.filename 是文件名
        if file and allowed_file(file.filename):
            
            # 获取文件名
            filename = file.filename
            print("接收到文件:", filename)  # 在控制台打印日志
            
            # 构建完整的保存路径
            # os.path.join() 智能地拼接路径（自动处理Windows和Linux的路径差异）
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            print("保存路径:", file_path)
            
            # 保存文件到uploads文件夹
            file.save(file_path)
            
            # --- 步骤4: 将文档存入向量数据库 ---
            # 先记下原来的文档名，解析失败时要还原，避免切到一个空集合
            old_collection_name = collection_name
            collection_name = filename

            # 调用rag.py中的save_to_db函数，将文档内容存入向量数据库
            # 返回值形如 {'code': 200, 'msg': 'success'}
            #         或 {'code': 400, 'msg': '解析失败：...'}
            result = save_to_db(file_path, collection_name=collection_name)

            # 解析失败（docx 内容为空、格式不对等）时：
            if result.get('code') != 200:
                if os.path.exists(file_path):
                    os.remove(file_path)
                collection_name = old_collection_name
                print(f"上传失败已回滚: {result.get('msg')}")
                return jsonify({'error': result.get('msg', '解析失败')}), 400

            print(f"文档已存入向量数据库，集合名称: {collection_name}")

            # 上传完成后，刷新页面
            return redirect(request.url)

        # 走到这里说明扩展名不在白名单内：明确告知用户，不要静默忽略
        allowed = '/'.join(sorted(ALLOWED_EXTENSIONS))
        flash(f'不支持的文件类型，仅支持: {allowed}')
        return jsonify({'error': f'不支持的文件类型，仅支持: {allowed}'}), 400
    
    # ====== 其他情况 ======
    else:
        return render_template('document_upload.html')


# -----------------------------------------------------------------------------
# 路由2: 聊天页面（首页）
# -----------------------------------------------------------------------------
@app.route('/')           # 根路径
@app.route('/chat/', methods=['GET', 'POST'])  # 也可以访问 /chat/
def chat():
    """
    【功能】处理智能问答
    【请求方式】
        GET: 用户打开聊天页面
        POST: 用户发送问题（AJAX请求）
    【流程】
        1. GET请求 -> 显示聊天页面
        2. POST请求 -> 接收问题 -> RAG检索 -> AI回答 -> 返回JSON
    """
    
    # ====== 情况1: 用户打开页面 (GET请求) ======
    if request.method == 'GET':
        return render_template('chat.html')
    
    # ====== 情况2: 用户发送问题 (POST请求) ======
    elif request.method == 'POST':
        # request.json 获取JSON格式的请求数据
        # .get('message') 获取message字段的值（用户输入的问题）
        message = request.json.get('message')
        session_id = request.json.get('session_id')  # 前端带来的会话ID
        print("用户提问:", message, "| 会话:", session_id)

        # 检查问题是否为空
        if message:
            # --- 步骤1: 找到会话；没有就新建一个（绑定当前文档） ---
            # 注意：新会话此时只在内存中，不写磁盘
            session = chat_store.load_session(session_id) if session_id else None
            if session is None:
                session = chat_store.create_session(collection_name)
            session_id = session['id']

            # --- 步骤2: 把用户提问存入会话 ---
            session = chat_store.add_message(session, 'user', message)

            # --- 步骤3: 多轮问答 —— 把历史消息（不含刚存的这条）传给 RAG ---
            response, search_results = rag_chat(
                question=message,
                collection_name=session['collection_name'],
                top_k=5,
                history=session['messages'][:-1]
            )

            # --- 步骤4: 把 AI 回答也存入会话（含检索片段） ---
            session = chat_store.add_message(session, 'assistant', response,
                                             sources=search_results)

            print('AI回答:', response)

            # 返回JSON格式的响应给前端
            # jsonify() 将Python字典转换为JSON字符串
            return jsonify({
                'response': response,             # AI的回答
                'search_results': search_results,  # 检索到的相关文档片段
                'session_id': session_id           # 会话ID（前端下次要带上）
            })
        else:
            # 如果问题为空，返回错误信息
            # 400 是HTTP状态码，表示"错误的请求"
            return jsonify({'error': '请输入问题'}), 400


# -----------------------------------------------------------------------------
# 路由3: 切换当前使用的文档（集合）
# -----------------------------------------------------------------------------
@app.route('/collection/', methods=['GET', 'POST'])
def collection():
    """
    【功能】管理和切换知识库（文档集合）
    【请求方式】
        GET: 获取所有文档列表和当前使用的文档
        POST: 切换当前使用的文档
    【用途】
        当上传了多个文档时，用户可以切换使用哪个文档进行问答
    """
    
    # 声明使用全局变量，这样修改会影响到其他函数
    global collection_name
    
    # ====== 情况1: 获取文档列表 (GET请求) ======
    if request.method == 'GET':
        # 获取uploads文件夹中的所有文件名
        name_list = os.listdir(UPLOAD_FOLDER)
        
        # 如果有文件，返回文件列表和当前使用的文档名
        if name_list:
            return {
                'name_list': name_list,           # 所有文档名称列表
                'collection_name': collection_name  # 当前使用的文档名
            }
        
        # 如果没有文件，返回空列表
        return {
            'name_list': [],
            'collection_name': collection_name
        }
    
    # ====== 情况2: 切换文档 (POST请求) ======
    elif request.method == 'POST':
        # 获取前端传来的新文档名称
        new_collection = request.json.get('collection_name')
        
        # 更新全局变量
        collection_name = new_collection
        
        print('已切换到文档:', collection_name)
        
        # 重定向到聊天页面
        return redirect('/chat/')
    
    # 其他情况，重定向到聊天页面
    return redirect(request.url)


# -----------------------------------------------------------------------------
# 路由4: 已上传文档列表（进入页面时检查）
# -----------------------------------------------------------------------------
@app.route('/documents/', methods=['GET'])
def documents():
    """
    【功能】检查 uploads 文件夹中已经上传了哪些文档
    【请求方式】GET: 页面加载时由前端调用
    【返回】文档列表（名称/大小/上传时间）+ 当前使用的文档名
    【用途】在聊天页面左侧下方展示已上传文档
    """
    docs = []
    for name in os.listdir(UPLOAD_FOLDER):
        file_path = os.path.join(UPLOAD_FOLDER, name)

        # 只统计真正的文件，且扩展名在白名单内
        if not os.path.isfile(file_path) or not allowed_file(name):
            continue

        stat = os.stat(file_path)
        docs.append({
            'name': name,
            'size_kb': round(stat.st_size / 1024, 1),
            'uploaded_at': time.strftime('%Y-%m-%d %H:%M', time.localtime(stat.st_mtime)),
        })

    return jsonify({'documents': docs, 'current': collection_name})


# -----------------------------------------------------------------------------
# 路由5: 会话历史（右侧面板）
# -----------------------------------------------------------------------------
@app.route('/sessions/', methods=['GET'])
def sessions():
    """
    【功能】获取所有会话的摘要列表
    【返回】[{id, title, collection_name, updated_at, message_count}, ...]
            按最后更新时间倒序
    """
    return jsonify({'sessions': chat_store.list_sessions()})


@app.route('/sessions/<session_id>/', methods=['GET'])
def session_detail(session_id):
    """
    【功能】获取某一个会话的完整记录（含全部消息）
    【用途】点击右侧会话历史条目时，把当时的聊天记录回显到页面
    """
    session = chat_store.load_session(session_id)
    if session is None:
        return jsonify({'error': '会话不存在'}), 404
    return jsonify(session)


@app.route('/sessions/<session_id>/', methods=['DELETE'])
def session_delete(session_id):
    """
    【功能】删除某个会话（把对应的本地记录文件删掉）
    【请求方式】DELETE: 点击右侧会话历史条目上的删除按钮时调用
    """
    ok = chat_store.delete_session(session_id)
    if not ok:
        return jsonify({'error': '会话不存在'}), 404
    return jsonify({'msg': '会话已删除'})


# =============================================================================
# 第六步：启动应用
# =============================================================================
# 当直接运行这个文件时（不是被导入时），执行以下代码
if __name__ == '__main__':
    # app.run() 启动Flask开发服务器
    # debug=True 开启调试模式：
    #   - 代码修改后自动重启
    #   - 出错时显示详细的错误信息
    #   - 不要在生产环境使用！
    app.run(debug=True, port=5001)
    
    # 启动后，在浏览器访问 http://127.0.0.1:5001
