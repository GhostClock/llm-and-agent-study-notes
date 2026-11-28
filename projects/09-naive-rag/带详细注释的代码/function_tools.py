"""
================================================================================
通用工具模块 (tools/function_tools.py) — 详细注释版

【模块作用】
    1. 定义一个装饰器 to_pinyin：把中文集合名 → 拼音 + 清洗成合法集合名。
       这个装饰器在 rag.py 的两个核心函数（save_to_db / rag_chat）上都被用到。
    2. 定义一个 call_qwen 函数：封装对通义千问（Qwen）大模型的调用。

【为什么需要 to_pinyin 装饰器】
    chromadb（向量数据库）对集合名有严格的字符要求：
        只允许 a-z A-Z 0-9 下划线 -，首尾必须是字母或数字，长度 3-512。
    而我们用「中文文件名」当知识库名（如 人事管理流程.docx），
    所以必须在使用前统一翻译并清洗。

【为什么放在 function_tools.py】
    这个文件其实是项目里 "跨业务复用的" 的工具集合。
    因为它已经迁移过几次位置，所以保留这个文件名兼容老引用，
    注释里说明清楚职责，不再扩展。
================================================================================
"""

# 正则表达式：用来清洗集合名里的非法字符
import re

# functools.wraps：保留原函数元信息（__name__、__doc__ 等），
# 否则装饰过的函数会变成 "chinese_to_pinyin"，影响调试和文档。
from functools import wraps

# pypinyin：把汉字转成拼音
#   pinyin   —— 主函数
#   Style    —— 输出风格枚举（NORMAL 不带声调）
from pypinyin import pinyin, Style


# =============================================================================
# 一、装饰器 to_pinyin
# =============================================================================

def to_pinyin(fn):
    """
    装饰器：把关键字参数 collection_name 从中文转拼音，并清洗成 chromadb 合法集合名，
    然后再调用原函数。

    典型输入 → 输出：
        "人事管理流程.docx"      → "renshiguanliliuchengdocx"
        "2026 年度报告(1).docx"  → "2026niandubaogao1docx"

    背景知识：
        chromadb 会校验集合名，规则在源码里大致是：
            长度 3-512；首尾必须是字母数字；中间只允许 [a-zA-Z0-9._-]。
        文件名里常见的 「括号、空格、顿号、CJK 标点」都会让它抛
            InvalidArgumentError。
        所以这里把它们统统剔掉，必要时再补一个 "col" 前缀防长度过短。

    用法：
        @to_pinyin
        def save_to_db(filepath, collection_name='collection_name'):
            ...
    """
    @wraps(fn)  # 保留原函数的 __name__/__doc__，便于日志和文档
    def chinese_to_pinyin(*args, **kwargs):
        # 1. 取出要处理的 collection_name（约定调用方总是用关键字参数传它）
        chinese_name = kwargs['collection_name']

        # 2. 把文件名里的点号和空格去掉（否则翻译后会残留 "." 和空格）
        chinese_name = chinese_name.replace('.', '')
        chinese_name = chinese_name.replace(' ', '')

        # 3. 汉字 → 拼音（不带声调，不取多音字）
        #    heteronym=False：一个字只取一个拼音，避免同一段文本多次检索得到的 key 不一致。
        pinyin_list = pinyin(chinese_name, style=Style.NORMAL, heteronym=False)

        # 4. 拼音列表 → 字符串：每个字取第一个拼音、全部小写
        pinyin_str = ''.join([word[0].lower() for word in pinyin_list])

        # 5. 安全清洗：只保留字母、数字、下划线、连字符
        #    括号、顿号、全角标点等统统丢弃 —— 否则 chromadb 会报
        #    "Expected a name containing 3-512 characters from [a-zA-Z0-9._-]"
        pinyin_str = re.sub(r'[^a-zA-Z0-9_-]', '', pinyin_str)

        # 6. 去掉首尾残留的下划线/连字符（chromadb 要求首尾必须是字母或数字）
        pinyin_str = pinyin_str.strip('_-')

        # 7. 兜底：万一被洗空了，或者清洗后太短（< 3 字符），补一个前缀凑够长度
        if len(pinyin_str) < 3:
            pinyin_str = 'col' + pinyin_str

        # 8. 把处理后的值回填到 kwargs 里
        kwargs['collection_name'] = pinyin_str

        # 9. 调用原函数（业务函数无需关心中文/拼音转换的细节）
        return fn(*args, **kwargs)

    return chinese_to_pinyin


# =============================================================================
# 二、call_qwen：调用通义千问 LLM
# =============================================================================

import os
from openai import OpenAI


def call_qwen(prompt=""):
    """
    调用阿里云 DashScope 上的通义千问大模型，传入一个字符串 prompt，返回纯文本回复。

    实现细节：
        - 走 DashScope 的 OpenAI 兼容接口（base_url 不同），对调用方屏蔽底层 SDK。
        - 每次调用都新建一个 OpenAI 客户端：客户端本身是轻量的，新建的代价可忽略，
          这样也避免和别的模块共享一个客户端导致配置被改动。
        - max_retries=3 网络抖动时由 SDK 内部重试。
        - temperature=0 让输出更确定（典型用于问答场景）。

    参数：
        prompt (str): 要发给模型的提示词。可以是用户问题，也可以是
                      「已知信息 + 问题」拼出来的完整 prompt。

    返回：
        str: 模型生成的回复内容（纯文本）。当 choices 为空时返回空串。
    """
    client = OpenAI(
        # 从环境变量读取 API key，避免硬编码到代码里
        api_key=os.getenv("DASHSCOPE_API_KEY"),
        # DashScope 的 OpenAI 兼容入口
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        # 网络抖动时让 SDK 自动重试 3 次
        max_retries=3
    )

    # 这里采用最简单的单消息（user）形式。
    # 如果以后想用系统提示引导模型风格，可以再追加一条 {"role": "system", ...}。
    messages = (
        [
            {"role": "user", "content": prompt},
        ]
    )

    # 发起 Chat Completions 请求
    response = client.chat.completions.create(
        model="qwen3.8-flash",  # 通义千问 3.8 flash 版本，速度快、性价比高
        messages=messages,
        temperature=0,           # 0 表示"更确定"，适合检索型问答
    )

    # response.choices[0].message.content 可能为 None（极少见，做 or '' 兜底）
    return response.choices[0].message.content or ""
