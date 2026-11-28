"""
================================================================================
结构化文本切分模块 (tools/structure_aware_chunking.py) — 详细注释版

【模块作用】
    把 parse_docx 输出的 Markdown 文本，按照标题层级切分成若干「块 chunk」。
    切分时保留"父级标题链"，这样每个块入库后还能带上上下文；
    检索时即使只匹配到子标题的正文，也能在 prompt 里还原出"它属于哪一章"。

【核心数据结构】
    标题树里的每个节点长这样：
        {
            "level":    int,        # 标题级别，0 表示根
            "title":    str,        # 标题文本
            "body":     list[str],  # 该标题下"直接"挂的正文行（不含子标题下的）
            "children": list[...]   # 子标题节点
        }

    每个块（chunk）的输出形如：
        {
            "text": "<父级链\\n\\n<正文>",
            "meta": {"breadcrumbs": ["第 1 章", "1.1 概述", ...]}
        }

【主要流程】
    1. _build_tree(md_text)：把 markdown 文本解析成标题树
    2. _collect_roots(tree, split_level)：从树里挑出"块起点"节点
       （级别 >= split_level 的节点 + 没有任何子标题的叶子节点）
    3. _render_body(node)：把节点的正文+所有子标题+子正文渲染成一段文本
    4. _make_chunk(header_lines, body)：拼出最终 chunk（含面包屑标题链）
    5. structure_chunk(...)：主入口，编排以上逻辑并加上"超长二次切分"、
       "过短块合并"等保护措施。

【容错兜底】
    如果整篇文档一个标题都没有（被识别成平铺文本），
    _collect_roots 收到的 roots 为空列表 —— 此时直接用根节点作为唯一块，
    再走二次切分逻辑。否则会切出 0 个块，表现为「文档传上去了但查不到」。
================================================================================
"""

import re                               # 正则：用于匹配标题行
from typing import List, Dict, Optional  # 类型注解，提升可读性


# -----------------------------------------------------------------------------
# 正则：标题行
#   `# 标题文本`     → 1 级
#   `###### 标题`    → 6 级
#   - ^ + # + 空格 + 任意内容 + 行尾
# -----------------------------------------------------------------------------
heading_pat = re.compile(r'^(#{1,6})\s+(.*)$')

# 代码块围栏（```...```）：代码块内即便有 # 开头的行也不应当作标题，
# 这里做一个简单的"在代码块内抑制标题识别"的开关。
fence_pat = re.compile(r'^```')


# =============================================================================
# 一、内部工具：构造节点 / 解析 markdown → 标题树
# =============================================================================

def _new_node(level: int, title: str) -> Dict:
    """
    构造一个标题树节点。

    参数：
        level (int): 标题级别（0 = 根节点）
        title (str): 标题文本

    返回：
        dict: 节点结构
    """
    return {
        "level":    level,
        "title":    title,
        "body":     [],    # 直接挂在该标题下的正文行（不包括子标题下的）
        "children": [],    # 子标题节点列表
    }


def _build_tree(md_text: str) -> Dict:
    """
    把整篇 markdown 文本解析成一棵「标题树」。

    实现细节：
        - 用一个栈 stack 维护「当前正在填的节点」；
        - 遇到一行 # 开头：弹出栈里所有 level >= 当前 level 的节点，再把当前节点
          挂上去、入栈；
        - 非标题行：作为当前栈顶节点的 body 一行。
        - 代码块围栏内的内容（含 # 开头的）保持原样进入 body，不被当成标题。

    参数：
        md_text: 已经 parse_docx 解析过的 markdown 字符串

    返回：
        dict: 根节点（level=0, title=''）
    """
    root = _new_node(0, "")
    stack = [root]           # 栈：始终保持「祖先节点在上面，自己在最上面」
    in_code = False          # 是否在 ``` 代码块内部

    for line in md_text.splitlines():

        # --- 代码块围栏切换 ---
        if fence_pat.match(line.strip()):
            in_code = not in_code
            stack[-1]["body"].append(line)   # 围栏本身也保留进 body
            continue

        # --- 在代码块内部、或不是标题行 ---
        m = heading_pat.match(line) if not in_code else None

        if m:
            # 标题行：取出级别、标题文本
            level = len(m.group(1))                          # # 的数量
            node = _new_node(level, m.group(2).strip())

            # 弹出栈里所有「级别 ≥ 当前标题」的节点，
            # 这样新节点会挂到真正比自己级别小一档的父节点下。
            # 比如栈底是 level=2，来了一个 level=3 的标题，栈顶还是它父节点，直接挂上即可。
            while stack[-1]["level"] >= level:
                stack.pop()
            stack[-1]["children"].append(node)
            stack.append(node)

        elif line.strip():
            # 普通行（且非空）：作为当前节点的 body 一行
            stack[-1]["body"].append(line)

        # 空行直接忽略，不计入任何节点的 body

    return root


# =============================================================================
# 二、收集"块起点"节点：哪些节点会成为独立 chunk
# =============================================================================

def _collect_roots(root: Dict, split_level: Optional[int]) -> List:
    """
    收集"块起点"节点。

    规则：
        - split_level 不为 None：
            只要子节点的 level >= split_level，就把它自己作为块起点，
            不再继续下钻。
        - split_level 为 None：
            一路下钻到最细的叶子为止，每个叶子单独成块。
        - 没有子标题的叶子节点（且自己有正文）自己成块，
          避免正文被父节点吞掉。

    参数：
        root        : _build_tree() 返回的根
        split_level : 见规则

    返回：
        list[tuple[node, path]]: 块起点节点 + 它到根节点的（级别, 标题）链
    """
    roots = []

    def rec(node, path):
        """
        递归遍历整棵树。

        参数：
            node: 当前节点
            path: 从根到当前父节点的（级别, 标题）路径
        """
        # 叶子节点（没有子标题）
        if not node["children"]:
            # 跳过根节点本身，只把"真·有正文的叶子"收集进来
            if node["level"] > 0 and node["body"]:
                roots.append((node, path))
            return

        # 非叶：遍历 children
        for c in node["children"]:
            # 路径上多一段自己
            p = path + [(c["level"], c["title"])]

            # split_level 给定时：级别到这就停
            if split_level is not None and c["level"] >= split_level:
                roots.append((c, p))
            else:
                # 没到 split_level 就继续下钻
                rec(c, p)

    rec(root, [])
    return roots


# =============================================================================
# 三、把节点渲染成一块文本
# =============================================================================

def _render_body(node: Dict) -> str:
    """
    输出当前节点的"完整正文"：
        直接正文 + 子标题（含子标题文本与子正文）+ 孙子标题 + ...

    递归实现：先拼自己 body，再让每个 child 重新递归 _render_body。

    参数：
        node: 当前节点

    返回：
        str: 用 \\n 串起来的多行文本
    """
    lines = list(node["body"])

    for c in node["children"]:
        # 把子标题也带上（这样从 chunk 文本就能看到层级）
        lines.append("#" * c["level"] + " " + c["title"])
        lines.append(_render_body(c))

    return "\n".join(lines)


# =============================================================================
# 四、构造一个 chunk dict
# =============================================================================

def _make_chunk(header_lines: List[str], body: str) -> Dict:
    """
    把"父级标题链"和"正文"拼成一个 chunk 对象。

    参数：
        header_lines (list[str]): 父级链，每个元素是 "# xxx" 形式的标题行
        body (str): 当前节点的正文（已经渲染好）

    返回：
        dict: { 'text': ..., 'meta': { 'breadcrumbs': [...] } }
    """
    head = "\n".join(header_lines)
    return {
        # 如果没有父级链，head 是空串，逻辑上等价于"chunk 就是 body 本身"
        "text": (head + "\n\n" + body) if head else body,
        # 把面包屑存进 meta，方便事后回看这条 chunk 属于哪条标题链
        "meta": {
            "breadcrumbs": [ln.lstrip("#").strip() for ln in header_lines]
        },
    }


# =============================================================================
# 五、主入口：structure_chunk
# =============================================================================

def structure_chunk(
    md_text: str,
    split_level: Optional[int] = None,
    max_len: int = 2000,
    min_len: int = 20,
) -> List[Dict]:
    """
    对一段 markdown 文本做结构化切分。

    参数：
        md_text     (str): 已解析的 markdown 文本
        split_level (int | None): 从第几级标题开始切。
                                   None 表示"按最细层级切"——每个叶子标题成块。
        max_len     (int): 块正文字符数上限；超过则按段落二次切分。
        min_len     (int): 块正文字符数下限；过短的块并入前一块（同一父级链下）。

    返回：
        list[dict]: 每个元素形如
            {
                "text": "<父级链\\n\\n<正文>",
                "meta": {"breadcrumbs": [...]}
            }

    兜底说明：
        整篇文档一个标题都没有时（企业文档常用"字体/间距假装标题"，
        解析出来就是平铺文本），_collect_roots 收不到任何块。
        这里把根节点作为唯一块兜底返回，再交给"超长二次切分"逻辑处理，
        否则会切出 0 个块 —— 表现是"上传成功却什么都查不到"。
    """
    # 1) 建树
    tree = _build_tree(md_text)

    # 2) 找出所有块起点
    roots = _collect_roots(tree, split_level)

    # 3) 兜底：树里只有 root 自己时，给它一个块起点
    if not roots and tree["body"]:
        roots = [(tree, [])]

    # 4) 逐个起点生成 chunk
    chunks = []
    for node, path in roots:
        # 父级标题链：每一层写成 "# xxx"
        header_lines = ["#" * lv + " " + t for lv, t in path]
        # 完整正文（递归把子标题也带进来）
        body = _render_body(node).strip()

        if not body:
            continue

        # ---------------- 超长块：按段落二次切分 ----------------
        # 单个块太长了检索效果不好，按段落再切；每个子块都前置相同的父级标题链。
        if len(body) > max_len:
            # 按空行（一个或多个连续空行）拆出段落
            paras = [p.strip() for p in body.split("\n\n") if p.strip()]

            buf = ""   # 当前正在累积的临时正文
            for p in paras:
                # 单段自身就 > max_len 时：硬切 + 立即清空 buf
                # （如果不做这一步，单个超长段会让 max_len 形同虚设）
                if len(p) > max_len:
                    if buf:
                        chunks.append(_make_chunk(header_lines, buf))
                        buf = ""
                    for i in range(0, len(p), max_len):
                        chunks.append(_make_chunk(header_lines, p[i:i + max_len]))
                    continue

                # 累积：把段落接到 buf 后面，没超过 max_len 就继续积
                # 2 是预留的"\n\n"分隔符长度
                if len(buf) + len(p) + 2 <= max_len:
                    buf += ("\n\n" + p) if buf else p
                else:
                    # 超过上限：先落盘旧的 buf，再把当前段落作为新 buf 起点
                    if buf:
                        chunks.append(_make_chunk(header_lines, buf))
                    buf = p

            # 别忘了最后一段
            if buf:
                chunks.append(_make_chunk(header_lines, buf))

        # ---------------- 长度合适：整块收下 ----------------
        else:
            chunks.append(_make_chunk(header_lines, body))

    # ---------------- 过短块合并 ----------------
    # 只有"同一父级链下"且当前块文本太短时才往前合。
    # 这样不相关的两块不会因为都不够长就被错误地拼到一起。
    merged = []
    for ch in chunks:
        if (merged
                and len(ch["text"]) < min_len
                and merged[-1]["meta"]["breadcrumbs"] == ch["meta"]["breadcrumbs"]):
            # 合到上一块尾部，中间加空行隔开
            merged[-1]["text"] += "\n\n" + ch["text"]
        else:
            merged.append(ch)

    return merged
