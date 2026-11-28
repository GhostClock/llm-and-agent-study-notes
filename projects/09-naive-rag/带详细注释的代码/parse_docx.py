"""
================================================================================
DOCX 解析模块 (tools/parse_docx.py) — 详细注释版

【模块作用】
    把一份 .docx 文件读成一段 Markdown 文本，输出（可选）落到一个 .md 文件里。

    这样做的目的是：让"以标题分层"的 docx 文档天然具备结构信息，
    后面用 structure_aware_chunking.py 切块时能按章节切，而不是死板地按长度切。

【输出规则（Markdown 约定）】
    - 检测到的标题    →  '#' * level + ' ' + 文本
    - List Number / Normal 段落 → '- ' + 文本
    - 其他段落        →  原文本
    - 表格            →  Markdown 表格语法（首行表头 + '| --- |' 行）

【标题识别策略（关键）】
    很多企业文档不"真正"使用 Word 的标题样式（Heading 1/2/3），
    而是用"字号 + 加粗"手画出来 —— 这种 docx 文档的样式名大多是
    "Body Text" / "Normal"，单看样式名一个标题都认不出来。

    我们的策略是按"整篇文档"二选一决定识别方式：
      - 文档里出现过任意一个标题样式     → 完全按样式名判断（保留旧行为）。
      - 文档里一个标题样式都没出现        → 改读 w:outlineLvl（大纲级别）。

    注意：为什么不是逐段混合判断？
        从 PDF/HTML 转过来的 docx，编号列表段（如 "1、考勤内容："）
        也会被带上 outlineLvl。逐段采用会把"正文"误判成"标题"，
        把切块结果打乱。
        实际经验是"全文统一一个策略"更稳。
================================================================================
"""

# python-docx 是读 .docx 最常用的库
import docx

# python-docx 内部类型：用于按文档树遍历段落和表格
from docx.document import Document as _Doc
from docx.table import Table
from docx.text.paragraph import Paragraph

# qn：python-docx 提供的工具，用于生成命名空间限定的 XML 标签名
#     例如 qn('w:outlineLvl') -> '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}outlineLvl'
from docx.oxml.ns import qn


# =============================================================================
# 一、识别"标题样式" 的映射表（兜底逻辑）
# =============================================================================
# 中文 Word 里样式名可能是「标题 1」，英文 Word 则是 "Heading 1"。
# Word 里"大纲级别"为 0 的段落样式自动识别为一级标题，所以这里把它们都收进来。
#
# 同时：识别到的样式名映射成"切分时希望展开到多深的层级"。
#   比如「标题 2」映射到 2，意味着"按这一级开始切块"时它就是块起点；
#   但其它样式（如 Title）映射到 1 是为了兜底识别。
STYLE_LEVELS = {
    # 顶级标题样式
    "Title": 1,
    "Heading 1": 1,
    # 二级标题
    "标题 1": 2,
    "Heading 2": 2,
    # 三级标题
    "标题 2": 3,
    "Heading 3": 3,
    "标题 3": 3,
    "Heading 4": 3,
}


# =============================================================================
# 二、读取段落的大纲级别（outlineLvl）
# =============================================================================

def _outline_level(paragraph):
    """
    从段落底层 XML 里取 w:outlineLvl，换算成 markdown 的标题级数（1~6）；
    取不到则返回 None。

    为什么需要这个函数？
        见模块顶部说明：有些 docx 标题是靠"字体/字号"画出来的，样式名根本不对，
        但大纲级别（outlineLvl）通常是准的。
        0 = 一级标题、1 = 二级标题、2 = 三级标题 ……
        9 表示"正文级别"，等价于没有标题信息。

    参数：
        paragraph: python-docx 的 Paragraph 对象

    返回：
        int | None: 1~6 表示标题级数；None 表示不是标题。
    """
    # paragraph._p 是底层 lxml 元素；pPr 是该段落的"段落属性"
    pPr = paragraph._p.pPr
    if pPr is None:
        return None

    # 在段落属性里找 w:outlineLvl 节点
    lvl = pPr.find(qn('w:outlineLvl'))
    if lvl is None:
        return None

    # 取出 val 属性
    val = lvl.get(qn('w:val'))
    # 只有 val 是数字且小于 9 时才视作标题级别
    if val is not None and val.isdigit() and int(val) < 9:
        # 大纲级别从 0 起算，markdown 的 # 从 1 起算；
        # 用 min(..., 6) 防止超过六级（最多 ######）
        return min(int(val) + 1, 6)
    return None


# =============================================================================
# 三、判断段落是不是标题、是哪一级
# =============================================================================

def _heading_level(paragraph, use_outline=False):
    """
    综合判断一个段落是不是标题、是哪一级标题。

    参数：
        paragraph   : python-docx 的 Paragraph 对象
        use_outline : 是否启用大纲级别识别。
                      —— 整个 docx 是否启用是 parse_docx 决定的，
                         这里只是按需开关。

    返回：
        int | None: 1~6 表示标题级数，None 表示不是标题。
    """
    # 先看大纲级别（仅当整篇文档已经确定"启用大纲级别策略"时）
    if use_outline:
        level = _outline_level(paragraph)
        if level:
            return level

    # 否则按 Word 的样式名兜底 —— 这种情况只在"文档用了标题样式"时启作用
    return STYLE_LEVELS.get(paragraph.style.name)


# =============================================================================
# 四、主函数：parse_docx
# =============================================================================

def parse_docx(file_path, out_path=None):
    """
    把 .docx 文件解析成 markdown 文本。

    参数：
        file_path (str):  待解析的 docx 路径
        out_path  (str|None): 可选；同时把结果写到本地文件（utf-8）

    返回：
        str:  解析后的 markdown 文本
    """
    # 加载文档对象
    doc = docx.Document(file_path)

    # -------------------------------------------------------------------------
    # 4.1  按文档顺序遍历"段落"和"表格"两种 block
    # -------------------------------------------------------------------------
    # python-docx 默认只把段落平铺出来，表格是分开的；
    # 这里借助 element.body.iterchildren() 在原始 XML 树中按文档顺序遍历，
    # 这样表格和段落之间的相对顺序才不会乱。
    def iter_blocks(parent):
        """生成器：按文档顺序产出 (Paragraph | Table) 对象。"""
        for child in parent.element.body.iterchildren():
            if child.tag == qn("w:p"):
                # 段落
                yield Paragraph(child, parent)
            elif child.tag == qn("w:tbl"):
                # 表格
                yield Table(child, parent)

    # 立刻把生成器展开成 list，方便后面两轮遍历
    blocks = list(iter_blocks(doc))

    # -------------------------------------------------------------------------
    # 4.2  全局决定标题识别策略：样式名 vs 大纲级别
    # -------------------------------------------------------------------------
    # 只要这篇文档里有过任意一个"样式名命中 STYLE_LEVELS"的段落，
    # 就视为「用标题样式写的文档」，完全按样式名判断（老逻辑不变）。
    #
    # 没有任何样式名命中时，认为它是"用字体字号画标题"的文档，
    # 切到 outlineLvl 策略，从而救回这些失落的层级结构。
    use_outline = not any(
        STYLE_LEVELS.get(p.style.name)
        for p in blocks if isinstance(p, Paragraph)
    )

    # -------------------------------------------------------------------------
    # 4.3  逐个 block 输出为 markdown 行
    # -------------------------------------------------------------------------
    lines = []
    for block in blocks:

        # ---------- 段落 ----------
        if isinstance(block, Paragraph):
            style = block.style.name                    # 段落的样式名
            text = block.text.strip()                   # 段落的纯文本
            if not text:
                continue                                # 空段落直接跳过

            # 判断标题等级（依据上面决定好的策略 + 该段落的样式/大纲）
            level = _heading_level(block, use_outline=use_outline)
            if level:
                lines.append("#" * level + " " + text)  # "# "、"## " 等
            elif style == "List Number" or style == "Normal":
                # 普通列表段：Markdown 用 "- " 开头
                lines.append("- " + text)
            else:
                # 其它段落维持原样
                lines.append(text)

        # ---------- 表格 ----------
        elif isinstance(block, Table):
            # 把每一行先转成 "cell1 | cell2 | ..." 形式
            rows = [[c.text.strip() for c in r.cells] for r in block.rows]

            # Markdown 表格语法：表头、分隔行、数据行
            lines.append("| " + " | ".join(rows[0]) + " |")          # 表头
            lines.append("|" + " --- |" * len(rows[0]))               # 分隔（| --- | --- |）
            for row in rows[1:]:
                lines.append("| " + " | ".join(row) + " |")           # 数据

    # 用双换行把每一行（block）隔开，符合 Markdown 段落规则
    result = "\n\n".join(lines)

    # 顺便落盘 —— 调试/复盘用
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(result)

    return result
