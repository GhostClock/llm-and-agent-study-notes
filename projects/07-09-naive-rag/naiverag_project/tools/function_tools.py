
# 导入需要的库
import re  # 正则表达式，用来清洗集合名里的非法字符
from functools import wraps  # 装饰器工具
from pypinyin import pinyin, Style  # 中文转拼音

# =============================================================================
# 工具装饰器: 将中文集合名转换为拼音
# =============================================================================

def to_pinyin(fn):
    """
    【功能】装饰器：将中文集合名转换为拼音，并清洗成合法的集合名
    【作用】有些数据库不支持中文作为标识符，所以把中文转成拼音更安全。
            但向量数据库对集合名还有字符要求（chromadb 的要求是：
            只允许 a-z A-Z 0-9 下划线 连字符，且首尾必须是字母或数字），
            文件名里的括号、中文标点等会直接让建集合失败，
            所以这里统一清洗掉。
    【例子】"人事管理流程.docx"     -> "renshiguanliliuchengdocx"
            "2026 年度报告(1).docx" -> "2026niandubaogao1docx"
    """
    @wraps(fn)  # 保留原函数的元信息
    def chinese_to_pinyin(*args, **kwargs):
        chinese_name = kwargs['collection_name']
        # 去掉文件名中的点号（.）
        chinese_name = chinese_name.replace('.', '')
        chinese_name = chinese_name.replace(' ', '')
        # 使用pypinyin库将中文转为拼音
        # style=Style.NORMAL: 普通风格，不带声调
        # heteronym=False: 不使用多音字
        pinyin_list = pinyin(chinese_name, style=Style.NORMAL, heteronym=False)
        
        # 将拼音列表拼接成字符串
        # word[0] 取每个字的第一个拼音
        # .lower() 转成小写
        pinyin_str = ''.join([word[0].lower() for word in pinyin_list])

        # 清洗：只保留字母、数字、下划线、连字符
        #   括号、顿号、全角标点等一律丢弃，否则 chromadb 会报
        #   InvalidArgumentError: Expected a name containing 3-512 characters from [a-zA-Z0-9._-]
        pinyin_str = re.sub(r'[^a-zA-Z0-9_-]', '', pinyin_str)
        # chromadb 要求首尾必须是字母或数字，去掉两端可能残留的下划线/连字符
        pinyin_str = pinyin_str.strip('_-')
        # 集合名至少 3 个字符；被清洗空了或过短时补一个前缀兜底
        if len(pinyin_str) < 3:
            pinyin_str = 'col' + pinyin_str

        # 替换参数中的中文名为拼音
        kwargs['collection_name'] = pinyin_str
        
        # 调用原函数
        return fn(*args, **kwargs)
    
    return chinese_to_pinyin
