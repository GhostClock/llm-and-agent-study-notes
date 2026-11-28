import docx
from docx.document import Document as _Doc
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

# 按「样式名」识别标题：老逻辑保留原样，作为读不到大纲级别时的兜底。
# 注意：中文 Word 存盘后样式名可能是内置英文名 Heading 1，也可能是「标题 1」，两套都认。
STYLE_LEVELS = {
    "Title": 1, "Heading 1": 1,
    "标题 1": 2, "Heading 2": 2,
    "标题 2": 3, "Heading 3": 3,
    "标题 3": 3, "Heading 4": 3,
}


def _outline_level(paragraph):
    """
    【功能】读取段落的大纲级别（w:outlineLvl），换算成 markdown 标题级数；读不到返回 None

    【为什么需要】
      很多企业文档、脚本生成的文档并不用 Word 的标题样式 ——
      段落样式名是 Body Text / Normal，标题是靠字体、字号、间距"画"出来的。
      只按样式名判断的话，这类文档一个标题都认不出来，
      文档的层级信息全丢，后面的结构切分会切出 0 个块，表现为"文档传不上去"。
      而这类文档的大纲级别（outlineLvl）通常是准的：
        0 = 一级标题、1 = 二级标题、2 = 三级标题 ……
    """
    pPr = paragraph._p.pPr
    if pPr is None:
        return None

    lvl = pPr.find(qn('w:outlineLvl'))
    if lvl is None:
        return None

    val = lvl.get(qn('w:val'))
    # 大纲级别 0~8 是标题级别；9 表示"正文级别"，等价于没有标题信息
    if val is not None and val.isdigit() and int(val) < 9:
        # 大纲级别从 0 起算，markdown 的 # 从 1 起算；最多到 ######
        return min(int(val) + 1, 6)
    return None


def _heading_level(paragraph, use_outline=False):
    """判断标题级别：返回 1~6 表示第几级标题，None 表示不是标题。

    use_outline=True 时才看大纲级别（由 parse_docx 按整篇文档的情况决定）。
    """
    if use_outline:
        level = _outline_level(paragraph)
        if level:
            return level
    return STYLE_LEVELS.get(paragraph.style.name)


def parse_docx(file_path, out_path=None):
    doc = docx.Document(file_path)

    # 按文档顺序遍历段落与表格，保留原始结构层次
    def iter_blocks(parent):
        for child in parent.element.body.iterchildren():
            if child.tag == qn("w:p"):
                yield Paragraph(child, parent)
            elif child.tag == qn("w:tbl"):
                yield Table(child, parent)

    blocks = list(iter_blocks(doc))

    # 判断这份文档是不是"用标题样式写的"：
    #   是   -> 完全按样式名判断（保持原有行为不变）
    #   不是 -> 说明标题是靠字体/字号"画"出来的，改看大纲级别 outlineLvl
    # 为什么按整篇文档二选一，而不是逐段混合判断：
    #   从 PDF / HTML 转过来的文档里，编号列表段（如"1、考勤内容："）
    #   也会带上 outlineLvl，逐段采用会把正文误判成标题、把切块结果打乱。
    use_outline = not any(
        STYLE_LEVELS.get(p.style.name)
        for p in blocks if isinstance(p, Paragraph)
    )

    lines = []
    for block in blocks:
        if isinstance(block, Paragraph):
            style = block.style.name
            text = block.text.strip()
            if not text:
                continue

            # 先判断是不是标题：大纲级别优先（仅在本文档用不着标题样式时），其次看样式名
            level = _heading_level(block, use_outline=use_outline)
            if level:
                lines.append("#" * level + " " + text)
            elif style == "List Number" or style == "Normal":
                lines.append("- " + text)
            else:
                lines.append(text)
        elif isinstance(block, Table):
            rows = [[c.text.strip() for c in r.cells] for r in block.rows]
            lines.append("| " + " | ".join(rows[0]) + " |")
            lines.append("|" + " --- |" * len(rows[0]))
            for row in rows[1:]:
                lines.append("| " + " | ".join(row) + " |")

    result = "\n\n".join(lines)

    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(result)

    return result

