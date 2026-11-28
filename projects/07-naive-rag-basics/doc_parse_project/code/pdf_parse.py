import re

import pdfplumber


def _table_to_md(rows):
    rows = [[(c or "").strip() for c in row] for row in rows]
    head = "| " + " | ".join(rows[0]) + " |"
    sep = "|" + " --- |" * len(rows[0])
    body = ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join([head, sep] + body)


def parse_pdf(file_path, out_path):
    lines = []
    title_done = False
    sentence_end = "。！？；：”」』"

    with pdfplumber.open(file_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            table = page.extract_table()
            table_md = _table_to_md(table) if table else None
            para = ""

            def flush():
                nonlocal para
                if para.strip():
                    lines.append(para.strip())
                para = ""

            skip = 0
            for raw in text.splitlines():
                if skip > 0:
                    skip -= 1
                    continue
                line = raw.strip()
                if not line:
                    flush()
                    continue
                # 标题与页脚
                if "经营分析报告" in line:
                    if not title_done:
                        lines.append("# " + line)
                        title_done = True
                    continue
                if "内部资料" in line or "请勿外传" in line:
                    continue
                # 表格：命中表头起始行则用 markdown 表格替换，并跳过数据行
                if table_md and table and line.startswith((table[0][0] or "").strip()):
                    flush()
                    lines.append(table_md)
                    skip = len(table) - 1
                    continue
                # 一级标题：一、二、三…
                if len(line) > 1 and line[0] in "一二三四五六七八九十" and line[1] == "、":
                    flush()
                    lines.append("## " + line)
                # 二级标题：形如 "3.1 xxx"（数字.数字 + 空格）
                elif re.match(r"^\d+\.\d+\s", line):
                    flush()
                    lines.append("### " + line)
                # 正文：按句末标点合并跨行段落
                else:
                    if para and para[-1] not in sentence_end:
                        para += (" " if para[-1].isascii() != line[0].isascii() else "") + line
                    else:
                        flush()
                        para = line
            flush()

    result = "\n\n".join(lines)

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(result)

    print(result)


if __name__ == "__main__":
    parse_pdf("../docs/04_2026Q1经营分析.pdf",
              "../output/pdf_parse_result.md")
