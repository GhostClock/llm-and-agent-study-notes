

# RAG 文档分块方法详解

## 0. 总览

六种方法按「切分依据」分成三档：

| 档位 | 方法 | 切分依据 | 是否需要模型 |
|---|---|---|---|
| 规则档 | 定长切分 | 固定长度 | 否 |
| 规则档 | 分隔符切分 | 指定分隔符 | 否 |
| 规则档 | 递归切分 | 分隔符优先级 + 长度上限 | 否 |
| 结构档 | 结构切分 | 文档自身的层级结构 | 否（需解析器） |
| 语义档 | 语义切分 | 相邻句向量的距离 | 是（embedding） |
| 语义档 | 模型切分 | LLM 判定的边界或改写 | 是（LLM） |

规律：**越往语义档，切分质量越高，但索引阶段的一次性成本涨得更快。** 多数场景的性价比拐点落在递归切分与结构切分之间。

---

## 1. 横向对比

| 方法 | 块长可控性 | 边界质量 | 索引成本 | 实现复杂度 | 典型参数 |
|---|---|---|---|---|---|
| 定长切分 | 强（严格等长） | 低（常切断句子） | 极低 | 极低 | 400 token / overlap 80 |
| 分隔符切分 | 弱（由原文决定） | 中（切点自然，长度失控） | 极低 | 极低 | `"\n\n"` + 强制长度校验 |
| 递归切分 | 强（有上限） | 中高（自然边界 + 不超长） | 低 | 低 | 500 字符 / overlap 100 |
| 结构切分 | 中（受结构约束） | 高（贴合真实主题） | 中（要解析文档） | 中 | H1–H3 + 最小/最大块长 |
| 语义切分 | 弱（方差大） | 高（话题边界） | 高（全量句子嵌入） | 中高 | 距离阈值取 P90 + 块长上限 |
| 模型切分 | 弱（由模型决定） | 最高（可改写为自包含） | 最高 | 高 | 8 句一批 / temperature 0 |

---

## 2. 定长切分（Fixed-size Chunking）

**一句话定位：** 不看内容，只看长度，最容易实现也最容易切坏。

### 工作原理

把文本按固定长度顺序切开。长度单位可以是字符，也可以是 token。相邻块之间可以保留一段重叠，用来缓解边界处的语义断裂。

### 关键参数

- `chunk_size`：块长度。常用 256–512 token。
- `chunk_overlap`：相邻块的重叠长度，一般取 chunk_size 的 10%–20%。

### 参考实现

```python
def fixed_chunk(text: str, size: int = 400, overlap: int = 80):
    """按字符定长切分。"""
    chunks, i = [], 0
    while i < len(text):
        chunks.append(text[i:i + size])
        i += size - overlap
    return chunks
```

### 适用场景

- 结构极差的原始文本：语音转写稿、日志、聊天记录
- 作为 baseline，用来对比其他切分方式的收益
- 对切分质量要求不高的快速原型

### 常见坑

- **大概率在句子或词语中间切断**，块首尾出现残句，embedding 质量明显下降。
- **中文按字符切和按 token 切差别很大。** 一个汉字约 0.6–1 个 token（取决于 tokenizer），按 400 字符切中文，实际语义量远超按 400 字符切英文。
- 表格和代码被切断后不可读，检索到了也没法用。
- overlap 设置过大时，同一信息被多个块重复承载，检索时挤占 top-k 名额。

---

## 3. 分隔符切分（Delimiter-based Chunking）

**一句话定位：** 只按一个（或一组）指定分隔符切开，切点必然落在自然边界上，但块长完全不由你决定。

### 工作原理

用指定的分隔符把文本切开，切完的片段直接作为块。切点落在分隔符处，所以不会切断句子。代价是**块长不可控** —— 一段可能是 50 字，也可能是一万字。

### 关键参数

- `separator`：分隔符。段落用 `"\n\n"`，句子用 `"。"`，逐行记录用 `"\n"`。
- `keep_separator`：切完后是否把分隔符保留在块尾（或块首）。
- `max_len`：**必填的安全阀**。超过这个长度的块必须再处理一次，否则会撞 embedding 模型的 max tokens 限制。

### 与「递归切分」的边界

这一点最容易混淆，说清楚：

| | 分隔符切分 | 递归切分 |
|---|---|---|
| 分隔符数量 | 单个或同层的一组 | 一个**优先级列表**，从粗到细 |
| 长度上限 | 不设（或事后校验） | 强制设，是核心机制 |
| 超长块处理 | 无（直接失败或被截断） | 自动降级到更细的分隔符继续切 |
| 切到字符级兜底 | 无 | 有 |
| 关系 | 递归切分的**特例** | 分隔符切分的**超集** |

一句话：递归切分 = 分隔符切分 + 长度上限 + 降级链。

### 参考实现

```python
def delimiter_chunk(text: str, sep: str = "\n\n", max_len: int = 1200,
                    keep_sep: bool = False) -> list[str]:
    """按分隔符切分。只保证切点落在分隔符处，不保证块长。"""
    parts = []
    for seg in text.split(sep):
        if not seg.strip():
            continue
        if len(seg) > max_len:
            raise ValueError(f"存在超长片段 {len(seg)} > {max_len}")
        parts.append(seg + (sep if keep_sep else ""))
    return parts
```

### 适用场景

- 格式高度规整的文本：按行记录的数据、逐条问答、日志条目
- 撰写时就以段落为单位、且段落长度天然接近的文档
- 需要严格保留段落边界的场景（如法条、条款）

### 常见坑

- **块长方差极大**，这是它最大的问题。一个 3000 字的段落会直接超限，必须配二次切分。
- 分隔符选错会切出大量空块或单字块，索引被垃圾块污染。
- 单一分隔符无法同时处理「段落」和「句子」两个尺度 —— 这正是递归切分被发明出来的原因。
- 如果事后只做「超限就截断」，会静默丢内容，且不报错。

---

## 4. 递归切分（Recursive Chunking）

**一句话定位：** 事实标准。保证块不超长，同时尽量落在自然边界。默认首选。

### 工作原理

给定一个分隔符优先级列表和一个长度上限：

1. 先用列表里最「粗」的分隔符切（通常是段落）。
2. 检查每个片段：不超长就保留。
3. 超长的片段，换列表里下一个更「细」的分隔符继续切。
4. 重复，直到切到字符级作为最终兜底。

这套「逐级降级」保证了两个目标同时成立：块长有上界，切点尽量自然。

### 关键参数

- `chunk_size`：长度上限。注意 LangChain 默认是**字符数**（1000），不是 token。
- `chunk_overlap`：重叠长度，建议为 chunk_size 的 10%–20%。
- `separators`：分隔符优先级列表，**必须针对中文改造**。
- `keep_separator` / `is_separator_regex`：细节开关。

### 分隔符列表怎么配

```text
通用中文文本：
["\n\n", "\n", "。", "！", "？", "；", "，", " ", ""]

英文文本（库默认）：
["\n\n", "\n", " ", ""]

源码：
["\nclass ", "\ndef ", "\n\n", "\n", " ", ""]
```

### 参考实现

```python
from langchain_text_splitters import RecursiveCharacterTextSplitter

splitter = RecursiveCharacterTextSplitter(
    chunk_size=500,
    chunk_overlap=100,
    separators=["\n\n", "\n", "。", "！", "？", "；", "，", " ", ""],
    keep_separator=True,
    length_function=len,        # 中文场景建议换成 tokenizer 计数
)
chunks = splitter.split_text(text)
```

### 适用场景

- **默认起点，能覆盖八成以上的普通文本场景。**
- 结构松散但语句完整的长文（报告、书稿、论文正文）。

### 常见坑

- **默认按字符计数，中文会吃亏。** 1000 字符的中文块，语义量远大于 1000 字符的英文块。上生产前把 `length_function` 换成 token 计数。
- **分隔符列表没有中文标点**，会一路降级到字符级硬切，等于悄悄退化成定长切分，而且不报错。
- overlap 的机制是「从上一块尾部回退」，不是在原文上重新对齐。overlap 过大会造成大量重复内容。
- 对表格、代码这类无标点的长内容会退化。

---

## 5. 结构切分（Structure-aware Chunking）

**一句话定位：** 按文档自己写的结构切。

### 工作原理

先解析出文档的结构树（Markdown 的 `#/##/###`、HTML 的 DOM 层级、Word 的大纲级别、PDF 的章节标题），再以结构节点为单位成块。

按文档自身的标题层级切块。每个块不仅包含当前层级的正文，还会把从根到当前标题的
**所有父级标题**连带着放在块的最前面，这样单独看任意一个块，也能知道
它出自文档的哪一章哪一节。

通过 `split_level` 参数控制「从第几级标题开始切」：

    split_level=None（默认）  → 按最细层级切：每个「叶子标题节点」成一个块
    split_level=2             → 从二级标题(##)起切：每个 ## 一节一个块，###/#### 归入块内
    split_level=3             → 从三级标题(###)起切
    split_level=4             → 从四级标题(####)起切



### 参考实现

```python
# 标题行：# 后面必须跟空格，1~6 级（# 到 ######）
heading_pat = re.compile(r'^(#{1,6})\s+(.*)$')
fence_pat = re.compile(r'^```')


def _new_node(level: int, title: str) -> Dict:
    """标题树节点：{"level", "title", "body"(直接正文), "children"(子标题)}"""
    return {"level": level, "title": title, "body": [], "children": []}


def _build_tree(md_text: str) -> Dict:
    """把 md 解析成一棵标题树。"""
    root = _new_node(0, "")
    stack = [root]
    in_code = False

    for line in md_text.splitlines():
        if fence_pat.match(line.strip()):
            in_code = not in_code
            stack[-1]["body"].append(line)
            continue
        m = heading_pat.match(line) if not in_code else None
        if m:
            level = len(m.group(1))
            node = _new_node(level, m.group(2).strip())
            while stack[-1]["level"] >= level:
                stack.pop()
            stack[-1]["children"].append(node)
            stack.append(node)
        elif line.strip():
            stack[-1]["body"].append(line)

    return root


def _collect_roots(root: Dict, split_level: Optional[int]) -> List:
    """收集「块起点」节点及其父级链。

    标题级别 >= split_level 的节点成为块起点，更粗层级继续下钻；
    没有子标题的叶子节点（有正文）自己成块，避免正文漏掉。
    split_level=None 表示一路下钻到最细（叶子），即按最细层级切。
    """
    roots = []

    def rec(node, path):
        if not node["children"]:
            if node["level"] > 0 and node["body"]:
                roots.append((node, path))
            return
        for c in node["children"]:
            p = path + [(c["level"], c["title"])]
            if split_level is not None and c["level"] >= split_level:
                roots.append((c, p))
            else:
                rec(c, p)

    rec(root, [])
    return roots


def _render_body(node: Dict) -> str:
    """输出块起点的正文：直接正文 + 子标题（含子标题文本与子正文）。"""
    lines = list(node["body"])
    for c in node["children"]:
        lines.append("#" * c["level"] + " " + c["title"])
        lines.append(_render_body(c))
    return "\n".join(lines)


def _make_chunk(header_lines: List[str], body: str) -> Dict:
    """把父级标题链 + 正文拼成一个块。"""
    return {
        "text": "\n".join(header_lines) + "\n\n" + body,
        "meta": {"breadcrumbs": [ln.lstrip("#").strip() for ln in header_lines]},
    }


# 结构切分
def structure_chunk(
    md_text: str,
    split_level: Optional[int] = None,
    max_len: int = 200,
    min_len: int = 20,
) -> List[Dict]:
    """结构切分。

    Args:
        md_text:     原始 Markdown 文本。
        split_level: 从第几级标题开始切。None 表示按最细层级切（每个叶子标题成块）。
        max_len:     块正文长度上限，超长块按段落二次切分（子块同样前置父级标题）。
        min_len:     块长度下限，过短块并入前一块（同一父级链下）。

    Returns:
        list[dict]，每项 {"text": 父级标题链 + 正文, "meta": {"breadcrumbs": [...]}}
        其中父级标题链（含当前标题）全部排在正文前面。
    """
    chunks = []
    for node, path in _collect_roots(_build_tree(md_text), split_level):
        header_lines = ["#" * lv + " " + t for lv, t in path]
        body = _render_body(node).strip()
        if not body:
            continue

        # 超长正文：按段落二次切分，每个子块同样前置父级标题链
        if len(body) > max_len:
            paras = [p.strip() for p in body.split("\n\n") if p.strip()]
            buf = ""
            for p in paras:
                if len(buf) + len(p) + 2 <= max_len:
                    buf += ("\n\n" + p) if buf else p
                else:
                    if buf:
                        chunks.append(_make_chunk(header_lines, buf))
                    buf = p
            if buf:
                chunks.append(_make_chunk(header_lines, buf))
        else:
            chunks.append(_make_chunk(header_lines, body))

    # 过短的块并入前一块（同一父级链下）
    merged = []
    for ch in chunks:
        if (merged and len(ch["text"]) < min_len
                and merged[-1]["meta"]["breadcrumbs"] == ch["meta"]["breadcrumbs"]):
            merged[-1]["text"] += "\n\n" + ch["text"]
        else:
            merged.append(ch)

    return merged

```

### 适用场景

- Markdown、HTML、技术文档、教材、规范手册、产品文档
- 任何「作者写的时候就分了层级」的语料

### 常见坑

- **PDF 和扫描件没有可靠结构。** 标题检测经常失败，需要先做版面还原（MinerU、Unstructured、marker 这类工具），否则会静默退化成按页或按字符切。
- **层级不平衡**：有的章节很长、有的只有一句，块长方差大，必须靠最小/最大块长兜住。
- **切完必须补长度校验。** 结构切分本身不保证块不超长，少了这道校验会出现 embedding 直接报错的块。

---

## 6. 语义切分（Semantic Chunking）

**一句话定位：** 检测「话题在哪里发生变化」，在跳变处切断。听起来最聪明，实际最难调。

### 工作原理

- 对⽂本先做句级切分
- 计算句⼦或短段的向量表示；
- 当相邻语义的相似度显著下降（发⽣“语义突变”）时设为切分点。

### 参数调优说明（仅参考）

- 阈值的含义：语义变化敏感度控制器，越低越容易切、越高越保守。

### 设定方式：

- 绝对阈值：例如使用余弦相似度，若 sim < 0.75 则切分（需按语料校准）。    
- 相对阈值：对全篇的相似度/新颖度分布估计均值μ与标准差σ，使用 μ ± λσ 作为阈值，更稳健。

### 初始的配置建议（仅限于中文技术/说明文档）：

- 窗口大小 window_size：2–4 句
- 最小/最大块长：min_chunk_chars=300–400，max_chunk_chars=1000–1200
- 阈值策略：novelty > μ + 0.8σ 或相似度 < μ - 0.8σ（先粗调后微调）    
- overlap：10% 左右或按“附加上一句”做轻量轮次重叠

### 参考实现[【需ollama部署bge-m3】

```python
def split_sentences_zh(text: str) -> List[str]:
    # 简易中文分句，可替换为 HanLP/Stanza 更稳健的实现
    pattern = re.compile(r'([^。！？；]*[。！？；]+|[^。！？；]+$)')
    return [m.group(0).strip()  for m in pattern.finditer(text)  if m.group(0).strip()]


def rolling_mean(vecs: np.ndarray, i: int, w: int) -> np.ndarray:
    s = max(0, i - w)
    e = min(len(vecs), i + w + 1)
    return vecs[s:e].mean(axis=0)


def semantic_chunk(
        text: str,
        model_name: str = "bge-m3",
        window_size: int = 2,
        min_chars: int = 3,
        max_chars: int = 110,
        lambda_std: float = 0.8,
        overlap_chars: int = 8,
) -> List[Dict]:
    sents = split_sentences_zh(text)
    print("sents:", sents)
    if not sents:
        return []

    # 使用ollama
    emb = ollama.embed(model_name, sents)['embeddings']
    emb = np.asarray(emb)
    print("emb.shape:", emb.shape)

    # 基于窗口均值的“新颖度”分数
    novelties = []
    for i in range(len(sents)):
        ref = rolling_mean(emb, i- 1, window_size) if i > 0 else emb[0]  # 得到窗口
        ref = ref / (np.linalg.norm(ref) + 1e-8)  # 归一化
        novelty = 1.0 - float(np.dot(emb[i], ref))
        novelties.append(novelty)
    novelties = np.array(novelties)
    # print("novelties:", novelties)  # 新颖度

    # 相对阈值：μ + λσ
    mu, sigma = float(novelties.mean()), float(novelties.std() + 1e-8)
    threshold = mu + lambda_std * sigma
    # print("threshold: ", threshold)  相对阈值

    chunks, buf, start_idx = [], "", 0

    def flush(end_idx: int):
        nonlocal buf, start_idx
        if buf.strip():
            chunks.append({
                "text": buf.strip(),
                "meta": {"start_sent": start_idx, "end_sent": end_idx - 1}
            })
        buf, start_idx = "", end_idx

    for i, s in enumerate(sents):
        # 若超长则先冲洗
        if len(buf) + len(s) > max_chars and len(buf) >= min_chars:
            flush(i)
            # 结构化重叠：附加上一个块的尾部
            if overlap_chars > 0 and len(s) < overlap_chars:
                buf = s
                continue

        buf += s

        # 达到最小长度后遇到突变则切分
        if len(buf) >= min_chars and novelties[i] > threshold:
            flush(i + 1)

    if buf:
        flush(len(sents))

    return chunks

```

### 适用场景

- 话题切换频繁、长短段落混杂的语料：访谈稿、会议记录、多人对话、书稿
- 已经用递归切分跑过评测，确认简单方法确实在切碎答案，且预算允许

### 常见坑

- **索引阶段成本翻倍**：每一句都要过一次 embedding。以 20 万字的语料为例，按平均 30 字一句就是近 7000 次调用。
- **块长方差极大**：可能切出一句一块，也可能一整块 3000 字。必须靠 `max_chunk_len` 兜底。
- **对「同话题内的详略变化」不敏感**：讲同一个主题时展开细节，句子措辞变化大，距离也可能突然变大，于是被误切。
- **收益存疑**：多项评测显示，相对于参数调好的递归切分，语义切分的提升幅度有限，而成本高出一个数量级。它更像「最后一公里的优化」，不是起点。
- 换 embedding 模型、换语言、换文档风格，阈值都要重新标定一次。

---

## 7. 模型切分（LLM-based Chunking）

**一句话定位：** 让模型来判边界。质量上限最高，成本和不确定性也最高。

### 边界判定

- 让 LLM 找出话题切换点，据此切分文本。

#### 思路：

  1. 文本按空行切成段落；
  2. 从当前起点向后累积段落，直到接近预算，形成一个「窗口」；
  3. 把窗口内带编号的段落交给 LLM，问「从哪一段开始内容明显变了」；
  4. 就在那个位置切开，下一块的起点设为它，回到第 2 步。

```python

import re
from pathlib import Path
from models import call_qwen

# 提示词
PROMPT = """下面是一组带编号的段落，选自一篇连续的叙事文本，编号是段落在全文中的真实序号。

请找出其中第一处内容相对前文明显发生变化的位置，也就是话题、场景或叙述重点发生切换的那一段。
注意两点：
1. 不要选列表中的第一段，它只是当前窗口的起点；
2. 如果窗口内所有段落都围绕同一话题、没有明显切换，请回答：Answer: none

{body}

只输出一行，格式为：Answer: <段落编号> 或 Answer: none"""


def load_paragraphs(path):
    """读文件，跳过 # 开头的小标题，按空行切段。"""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    text = "\n".join(l for l in lines if not l.startswith("#"))
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def ask_llm(paragraphs, ids):
    """问模型窗口内哪一段是话题切换点，返回该段下标；"""
    body = "\n\n".join(f"{i}. {paragraphs[i]}" for i in ids)
    nums = re.findall(r"\d+", call_qwen(PROMPT.format(body=body)))
    return int(nums[0]) if nums else None


# 边界切分
def split_by_boundary(paragraphs, budget, find_boundary=ask_llm):
    """滑窗推进：在窗口内判一次边界，从边界处开始下一块。"""
    chunks, start = [], 0
    while start < len(paragraphs):
        end, size = start, 0
        while end < len(paragraphs) and size < budget:
            size += len(paragraphs[end])
            end += 1
        if end - start > 1:       # 窗口内至少两段才值得判
            b = find_boundary(paragraphs, list(range(start, end)))
            end = b if b and start < b <= end else end
        chunks.append((start, end - 1))
        start = end
    return chunks

```



### 适用场景

- 语料规模不大、但答案质量要求极高：法律、医疗、金融合规
- 作为前面五档方法的补丁，只对「检索失败的块」做增强，而不是全量上模型



