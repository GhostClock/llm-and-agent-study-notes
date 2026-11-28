import docx
from docx.document import Document as _Doc
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph


def parse_docx(file_path, out_path):
    doc = docx.Document(file_path)

    # 按文档顺序遍历段落与表格，保留原始结构层次
    def iter_blocks(parent):
        for child in parent.element.body.iterchildren():
            if child.tag == qn("w:p"):
                yield Paragraph(child, parent)
            elif child.tag == qn("w:tbl"):
                yield Table(child, parent)

    lines = []
    for block in iter_blocks(doc):
        if isinstance(block, Paragraph):
            style = block.style.name
            text = block.text.strip()
            if not text:
                continue
            if style == "Title":
                lines.append("# " + text)
            elif style == "标题 1":
                lines.append("## " + text)
            elif style == "标题 2":
                lines.append("### " + text)
            elif style == "List Number":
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

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(result)

    print(result)


if __name__ == "__main__":
    parse_docx("../docs/03_供应商管理办法.docx",
               "../output/docx_parse_result.md")

