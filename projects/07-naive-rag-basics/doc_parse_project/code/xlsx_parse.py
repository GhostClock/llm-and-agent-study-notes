import openpyxl


def _fill_merged(ws):
    # 把合并单元格左上角的值填充到整个合并区域，返回二维值矩阵
    grid = [[c.value for c in row] for row in ws.iter_rows()]
    for rng in ws.merged_cells.ranges:
        top = ws.cell(rng.min_row, rng.min_col).value
        for r in range(rng.min_row, rng.max_row + 1):
            for c in range(rng.min_col, rng.max_col + 1):
                grid[r - 1][c - 1] = top
    return grid


def _cell_str(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def parse_xlsx(file_path, out_path):
    wb = openpyxl.load_workbook(file_path, data_only=True)
    lines = []

    for ws in wb.worksheets:
        grid = _fill_merged(ws)

        # 整行合并的标题行 → 一级标题
        if grid and len(set(map(str, grid[0]))) == 1:
            lines.append("# " + _cell_str(grid[0][0]))
            grid = grid[1:]
        if not grid:
            continue

        # 表头：自第一行起连续不含数字的行；数据从首个含数字的行开始
        header_rows, data_start = [], 0
        for i, row in enumerate(grid):
            if any(isinstance(c, (int, float)) for c in row if c is not None):
                data_start = i
                break
            header_rows.append(row)
        ncols = max(len(r) for r in header_rows)

        # 多层表头压缩为单层：逐列自上而下取值、去相邻重复后用 “-” 连接
        header = []
        for c in range(ncols):
            parts = []
            for r in header_rows:
                val = _cell_str(r[c]) if c < len(r) else ""
                if val and (not parts or parts[-1] != val):
                    parts.append(val)
            header.append("-".join(parts))

        lines.append("## " + ws.title)
        lines.append("| " + " | ".join(header) + " |")
        lines.append("|" + " --- |" * ncols)
        for row in grid[data_start:]:
            cells = [_cell_str(row[c]) if c < len(row) else "" for c in range(ncols)]
            lines.append("| " + " | ".join(cells) + " |")

    result = "\n\n".join(lines)

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(result)

    print(result)


if __name__ == "__main__":
    parse_xlsx("../docs/05_IT预算分配表.xlsx",
               "../output/xlsx_parse_result.md")

