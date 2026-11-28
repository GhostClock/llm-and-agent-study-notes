from __future__ import annotations

import json
import math
import re
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from .policy import should_be_core, should_remember


def _now() -> datetime:
    """返回带 UTC 时区的当前时间。"""

    return datetime.now(timezone.utc)


def _iso(value: datetime | None = None) -> str:
    """把时间转换为数据库统一使用的 ISO 8601 字符串。"""

    return (value or _now()).isoformat()


def _datetime(value: str) -> datetime:
    """解析 ISO 8601 字符串，并统一转换为 UTC 时间。"""

    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


# 情景召回时忽略的中文停用词。jieba 负责真实分词，这里只需过滤虚词/句式词，
# 避免像固定双字切分那样产生跨字边界的噪声。
_EPISODE_STOPWORDS = frozenset({
    "的", "了", "吗", "呢", "吧", "啊", "呀", "哦", "嘛", "是", "在", "有", "和", "与", "或",
    "我", "你", "他", "她", "它", "我们", "你们", "他们", "她们", "它们", "这", "那",
    "什么", "时候", "上次", "之前", "之后", "以前", "请问", "现在", "今天", "昨天", "明天",
    "怎么", "如何", "哪里", "哪儿", "为什么", "哪个", "哪些", "一个", "一下", "有没有",
    "记得", "忘记", "知道", "觉得", "感觉", "可以", "需要", "想要", "可能", "应该",
    "会", "就", "都", "还", "也", "很", "太", "更", "比较", "关于", "是否", "然后", "但是",
    "因为", "所以", "如果", "那么", "为了", "正在", "已经", "没有", "不是", "还是", "对",
    "给你", "帮我", "请", "介绍", "说一下", "说说", "讲讲", "谈谈", "一下",
    "提到", "说过", "聊过", "谈到", "问过", "讲过", "做过", "讨论",
})


def _segment_query(query: str) -> list[str]:
    """对中文/英文混排的查询做真实分词并去掉噪声词。

    返回可用的检索词：ASCII 词长度>=2，中文词长度>=2，停用词与单字噪声一律丢弃。
    jieba 惰性导入，避免拖慢包启动。
    """
    import jieba

    words = []
    for word in jieba.cut(query, cut_all=False):
        word = word.strip().lower()
        if not word or word in _EPISODE_STOPWORDS:
            continue
        if re.fullmatch(r"[a-z0-9_]+", word):
            if len(word) >= 2:
                words.append(word)
        elif len(word) >= 2:
            words.append(word)
    return list(dict.fromkeys(words))


def _results(value: Any) -> list[dict[str, Any]]:
    """兼容 Mem0 的字典或列表返回格式，只保留合法记录。"""

    if isinstance(value, dict):
        value = value.get("results", [])
    return [item for item in value or [] if isinstance(item, dict)]


class ProductionMemory:
    """Mem0 数据面外的生产治理层。

    Mem0/Qdrant 负责事实提取和候选检索，本类负责主记录状态、版本窗口、
    作用域、审计、证据归档以及隐私生命周期。
    """

    def __init__(self, mem0: Any, governance_path: str | Path, llm: Any | None = None) -> None:
        """初始化 Mem0 数据面、治理数据库和可选冲突判定模型。"""

        self.mem0 = mem0
        self.llm = llm
        self.path = str(governance_path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.connection = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA busy_timeout=5000")
        self._create_schema()

    def _create_schema(self) -> None:
        """创建治理表，并以增量加列方式兼容旧版数据库。"""

        # 主记录只保留当前治理状态；历史版本单独写入 memory_versions。
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS memory_governance (
                memory_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                memory TEXT NOT NULL,
                scope TEXT NOT NULL DEFAULT 'global',
                scope_id TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'explicit',
                importance REAL NOT NULL DEFAULT 0.6,
                confidence REAL NOT NULL DEFAULT 0.9,
                tier TEXT NOT NULL DEFAULT 'searchable',
                status TEXT NOT NULL DEFAULT 'active',
                expires_at TEXT,
                access_count INTEGER NOT NULL DEFAULT 0,
                last_accessed_at TEXT,
                stale_at TEXT,
                valid_from TEXT,
                valid_to TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_governance_user
                ON memory_governance(user_id, status, scope, scope_id, updated_at DESC);

            -- 版本链用于追溯事实在什么时间窗口内成立。
            CREATE TABLE IF NOT EXISTS memory_versions (
                version_id TEXT PRIMARY KEY,
                memory_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                memory TEXT NOT NULL,
                event TEXT NOT NULL,
                valid_from TEXT,
                valid_to TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_versions_memory
                ON memory_versions(memory_id, created_at DESC);

            CREATE TABLE IF NOT EXISTS evidence_archive (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                thread_id TEXT NOT NULL,
                project_id TEXT NOT NULL DEFAULT '',
                messages_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_evidence_user
                ON evidence_archive(user_id, created_at DESC);

            CREATE TABLE IF NOT EXISTS memory_audit (
                id TEXT PRIMARY KEY,
                memory_id TEXT,
                user_id TEXT NOT NULL,
                action TEXT NOT NULL,
                detail_json TEXT,
                reason TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_audit_user
                ON memory_audit(user_id, created_at DESC);
            """
        )
        audit_columns = {
            row["name"] for row in self.connection.execute("PRAGMA table_info(memory_audit)").fetchall()
        }
        if "detail_json" not in audit_columns:
            # 兼容早期使用 before_json/after_json 的治理数据库。
            self.connection.execute("ALTER TABLE memory_audit ADD COLUMN detail_json TEXT")
        governance_columns = {row["name"] for row in self.connection.execute("PRAGMA table_info(memory_governance)")}
        if "valid_from" not in governance_columns:
            self.connection.execute("ALTER TABLE memory_governance ADD COLUMN valid_from TEXT")
        if "valid_to" not in governance_columns:
            self.connection.execute("ALTER TABLE memory_governance ADD COLUMN valid_to TEXT")
        if "tier" not in governance_columns:
            self.connection.execute("ALTER TABLE memory_governance ADD COLUMN tier TEXT NOT NULL DEFAULT 'searchable'")
        version_columns = {row["name"] for row in self.connection.execute("PRAGMA table_info(memory_versions)")}
        evidence_columns = {row["name"] for row in self.connection.execute("PRAGMA table_info(evidence_archive)")}
        if "project_id" not in evidence_columns:
            self.connection.execute("ALTER TABLE evidence_archive ADD COLUMN project_id TEXT NOT NULL DEFAULT ''")
        if "valid_from" not in version_columns:
            self.connection.execute("ALTER TABLE memory_versions ADD COLUMN valid_from TEXT")
        if "valid_to" not in version_columns:
            self.connection.execute("ALTER TABLE memory_versions ADD COLUMN valid_to TEXT")
        if "status" not in version_columns:
            self.connection.execute("ALTER TABLE memory_versions ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")
        self.connection.execute("UPDATE memory_governance SET valid_from=COALESCE(valid_from, created_at) WHERE valid_from IS NULL")
        self.connection.execute("UPDATE memory_versions SET valid_from=COALESCE(valid_from, created_at) WHERE valid_from IS NULL")

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        """串行执行治理事务，避免版本、主记录和审计只写入一部分。"""

        with self._lock:
            self.connection.execute("BEGIN IMMEDIATE")
            try:
                yield
            except Exception:
                self.connection.execute("ROLLBACK")
                raise
            else:
                self.connection.execute("COMMIT")

    def add(self, messages: list[dict[str, str]], user_id: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        """写入一轮交互，并在 Mem0 ADD 后执行主记录冲突收敛。"""
        metadata = dict(metadata or {})
        allowed, reason = should_remember(messages)
        if not allowed:
            self.record_write_skip(user_id, reason)
            # 把跳过原因随结果返回，调用方（如写入中间件）据此生成 trace，避免重复调用写入门控。
            return {"results": [], "skip_reason": reason}
        scope = str(metadata.get("scope") or ("project" if metadata.get("project_id") else "global"))
        scope_id = str(metadata.get("project_id") if scope == "project" else metadata.get("thread_id") if scope == "session" else "")
        # Core Memory：身份/目标/硬约束等关键状态提升重要性，进入每轮常驻分层。
        # tier 在此处一次性决定，避免与 _record_event 各维护一套 core 判定规则。
        user_text = " ".join(str(m.get("content", "")) for m in messages if str(m.get("role", "")) == "user")
        is_core = should_be_core(user_text)
        if is_core:
            metadata["importance"] = max(float(metadata.get("importance", 0.0)), 0.9)
        metadata.setdefault("tier", "core" if is_core else "searchable")
        metadata.update({"scope": scope, "scope_id": scope_id, "source": metadata.get("source", "explicit")})
        self._archive(messages, user_id, str(metadata.get("thread_id", "")), str(metadata.get("project_id") or ""))
        write_time = _iso()
        # 先让 Mem0 完成事实提取和向量写入，再由治理层处理旧 active 版本。
        result = self.mem0.add(messages, user_id=user_id, metadata=metadata)
        items = _results(result)
        for item in items:
            if str(item.get("event", "")).upper() == "ADD":
                self._supersede_conflicts(item, user_id, metadata, write_time)
            self._record_event(item, user_id, metadata, write_time)
        return {"results": items}

    def _supersede_conflicts(self, item: dict[str, Any], user_id: str, metadata: dict[str, Any], now: str) -> None:
        """关闭被新事实取代的旧版本；旧向量保留，由召回过滤负责屏蔽。"""

        memory_id = str(item.get("id", ""))
        memory = str(item.get("memory", "")).strip()
        if not memory_id or not memory:
            return
        # 检索层只提供候选，是否冲突必须以治理状态和作用域为准。
        candidates = _results(self.mem0.search(memory, top_k=50, filters={"user_id": user_id}))
        scope = str(metadata.get("scope", "global"))
        scope_id = str(metadata.get("scope_id", ""))
        conflicts = []
        for candidate in candidates:
            candidate_id = str(candidate.get("id", ""))
            if candidate_id in {"", memory_id}:
                continue
            row = self._governance(candidate_id)
            if row is None or row["status"] not in {"active", "stale"}:
                continue
            if row["scope"] != scope or row["scope_id"] != scope_id:
                continue
            if self._judge_conflict(memory, str(row["memory"])):
                conflicts.append(row)
        if not conflicts:
            return
        with self._transaction():
            for row in conflicts:
                # 旧事实不从向量库删除，保留它以支持历史追溯和索引重建。
                self.connection.execute(
                    """UPDATE memory_governance
                    SET status='superseded', valid_to=?, updated_at=?
                    WHERE memory_id=? AND status IN ('active','stale')""",
                    (now, now, row["memory_id"]),
                )
                self.connection.execute(
                    """UPDATE memory_versions SET status='superseded', valid_to=?
                    WHERE memory_id=? AND status='active' AND valid_to IS NULL""",
                    (now, row["memory_id"]),
                )
                self._audit_row(
                    user_id,
                    "SUPERSEDE",
                    "write_conflict_resolution",
                    row["memory_id"],
                    {"old_memory": row["memory"], "new_memory": memory, "new_memory_id": memory_id},
                )

    def _judge_conflict(self, new_memory: str, old_memory: str) -> bool:
        """用大模型判定新事实是否推翻旧事实；未注入模型时保守地不推翻。"""

        if self.llm is None:
            return False
        from langchain_core.messages import HumanMessage, SystemMessage

        system = (
            "你是记忆冲突判定器。判断「新事实」是否推翻（supersede）了「旧事实」。\n"
            "推翻：两者矛盾、互斥，新事实代表用户的最新状态，旧事实已过时，应关闭旧事实。\n"
            "并存：两者互补、独立或描述不同属性，应同时保留。\n"
            "只输出一个词：supersede 或 keep。"
        )
        user = f"新事实：{new_memory}\n旧事实：{old_memory}"
        try:
            response = self.llm.invoke([SystemMessage(content=system), HumanMessage(content=user)])
        except Exception:
            return False
        text = str(getattr(response, "content", response)).strip()
        return "supersede" in text.lower() or "推翻" in text or "取代" in text

    def search(self, query: str, *, filters: dict[str, Any]) -> dict[str, Any]:
        """先由 Mem0 粗召回，再用主记录过滤和重排。"""
        user_id = str(filters["user_id"])
        coarse_limit = max(20, int(filters.get("limit", 10)) * 10)
        # Mem0 只负责“哪些事实可能相关”，不负责判断事实当前是否有效。
        candidates = _results(self.mem0.search(query, top_k=coarse_limit, filters={"user_id": user_id}))
        now = _now()
        scored = []
        for item in candidates:
            memory_id = str(item.get("id", ""))
            if not memory_id:
                continue
            row = self._governance(memory_id)
            if row is None:
                self._bootstrap(item, user_id)
                row = self._governance(memory_id)
            if row is None or not self._visible(row, filters, now):
                continue
            semantic = float(item.get("score") or 0.0)
            updated_at = _datetime(row["updated_at"])
            age_days = max(0.0, (now - updated_at).total_seconds() / 86400)
            decay = 0.005 if row["importance"] >= 0.8 else 0.02 if row["importance"] >= 0.5 else 0.05
            recency = math.exp(-decay * age_days)
            stale_penalty = 0.8 if row["status"] == "stale" else 1.0
            score = stale_penalty * (0.65 * semantic + 0.175 * row["importance"] + 0.175 * recency)
            enriched = {**item, **self._public_governance(row), "score": round(score, 6), "semantic_score": semantic}
            scored.append(enriched)
        scored.sort(key=lambda item: item["score"], reverse=True)
        results = scored[: int(filters.get("limit", 10))]
        if results:
            with self._transaction():
                self.connection.executemany(
                    "UPDATE memory_governance SET access_count=access_count+1, last_accessed_at=? WHERE memory_id=?",
                    [(_iso(now), item["id"]) for item in results],
                )
        return {
            "results": results,
            "trace": {
                "mem0_candidates": len(candidates),
                "governed_candidates": len(scored),
                "weights": {"semantic": 0.65, "importance": 0.175, "recency": 0.175},
            },
        }

    def search_episodes(self, query: str, *, filters: dict[str, Any], limit: int = 3) -> dict[str, Any]:
        """按用户、项目和会话作用域检索历史交互原文。"""
        user_id = str(filters["user_id"])
        terms = _segment_query(query)
        if not terms:
            return {"results": []}
        project_id = str(filters.get("project_id") or "")
        scope = (user_id, project_id)
        # 先统计每个查询词在整个证据库里的出现行数，用于区分通用词与特征词。
        df = {}
        for term in terms:
            df[term] = self.connection.execute(
                "SELECT COUNT(*) FROM evidence_archive WHERE user_id=? AND project_id=? AND LOWER(messages_json) LIKE ?",
                (*scope, f"%{term}%"),
            ).fetchone()[0]
        # 特征词缺失检测：若查询的某个词在证据库中完全不存在，说明用户问的内容
        # 之前并未讨论过，返回空比返回仅命中通用词（如 agent）的噪声更准确。
        if any(count == 0 for count in df.values()):
            return {"results": []}
        clauses = " OR ".join("LOWER(messages_json) LIKE ?" for _ in terms)
        rows = self.connection.execute(
            f"SELECT id, thread_id, messages_json, created_at FROM evidence_archive "
            f"WHERE user_id=? AND project_id=? AND ({clauses}) ORDER BY created_at DESC LIMIT 200",
            (*scope, *[f"%{term}%" for term in terms]),
        ).fetchall()
        total = self.connection.execute(
            "SELECT COUNT(*) FROM evidence_archive WHERE user_id=? AND project_id=?", scope
        ).fetchone()[0]

        def _idf(term: str) -> float:
            # 出现越少的词越有区分度；df==0 已在上方排除，这里做平滑兜底。
            return math.log1p(total) / math.log1p(df[term]) if df[term] else math.log1p(total) + 1.0

        results = []
        for row in rows:
            # 不排除当前 thread：用户问「上次/什么时候提到 X」时，X 很可能正是在
            # 本对话里说的，排除会让情景召回永远找不到它。
            try:
                messages = json.loads(row["messages_json"])
            except (TypeError, json.JSONDecodeError):
                continue
            text = " ".join(str(message.get("content", "")) for message in messages if isinstance(message, dict)).lower()
            # 按 IDF 加权：命中越稀有的查询词越有价值，通用词（agent/系统）权重低。
            score = sum(text.count(term) * _idf(term) for term in terms if term in text)
            results.append({
                "id": row["id"],
                "thread_id": row["thread_id"],
                "messages": messages,
                "created_at": row["created_at"],
                "score": round(score, 6),
            })
        results.sort(key=lambda item: (item["score"], item["created_at"]), reverse=True)
        return {"results": results[: max(1, int(limit))]}

    def get_all(self, *, filters: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
        """列出指定作用域内当前仍有效的全部长期事实。"""

        user_id = str(filters["user_id"])
        items = _results(self.mem0.get_all(filters={"user_id": user_id}, top_k=1000))
        results = []
        now = _now()
        for item in items:
            memory_id = str(item.get("id", ""))
            if not memory_id:
                continue
            row = self._governance(memory_id)
            if row is None:
                self._bootstrap(item, user_id)
                row = self._governance(memory_id)
            if row is not None and self._visible(row, filters, now):
                results.append({**item, **self._public_governance(row)})
        results.sort(key=lambda item: (item["importance"], item["updated_at"]), reverse=True)
        return {"results": results}

    def get_core(self, *, filters: dict[str, Any], limit: int = 3) -> dict[str, list[dict[str, Any]]]:
        """返回每轮常驻的 Core Memory（tier='core' 且仍有效），受上下文预算限制。"""

        user_id = str(filters["user_id"])
        now = _now()
        rows = self.connection.execute(
            "SELECT * FROM memory_governance WHERE user_id=? AND tier='core' ORDER BY importance DESC, updated_at DESC",
            (user_id,),
        ).fetchall()
        results = []
        for row in rows:
            if self._visible(row, filters, now):
                results.append(self._public_governance(row))
                if len(results) >= limit:
                    break
        return {"results": results}

    def delete(self, memory_id: str, user_id: str | None = None) -> None:
        """删除 Mem0 索引记录，并关闭主记录的当前有效窗口。"""
        row = self._governance(memory_id)
        if row is None or (user_id is not None and row["user_id"] != user_id):
            raise KeyError(memory_id)
        self.mem0.delete(memory_id)
        now = _iso()
        with self._transaction():
            self.connection.execute(
                """UPDATE memory_versions SET valid_to=?, status='superseded'
                WHERE memory_id=? AND status='active' AND valid_to IS NULL""",
                (now, memory_id),
            )
            self.connection.execute("UPDATE memory_governance SET status='deleted', updated_at=? WHERE memory_id=?", (now, memory_id))
            self.connection.execute(
                """INSERT INTO memory_versions
                (version_id, memory_id, user_id, memory, event, valid_from, valid_to, status, created_at)
                VALUES (?, ?, ?, ?, 'DELETE', ?, ?, 'superseded', ?)""",
                (str(uuid.uuid4()), memory_id, row["user_id"], row["memory"], now, now, now),
            )
            self._audit_row(row["user_id"], "DELETE", "user_request", memory_id, {"memory": row["memory"]})

    def get_history(self, memory_id: str, user_id: str) -> list[dict[str, Any]]:
        """校验事实归属后，返回 Mem0 保存的原始变更历史。"""

        row = self._governance(memory_id)
        if row is None or row["user_id"] != user_id:
            return []
        history = self.mem0.history(memory_id)
        return history if isinstance(history, list) else _results(history)

    def maintain(self, user_id: str | None = None, now: datetime | None = None) -> dict[str, int]:
        """执行过期、降级为 stale 和归档三类生命周期维护。"""

        now = now or _now()
        user_sql = " AND user_id=?" if user_id else ""
        args = [user_id] if user_id else []
        with self._transaction():
            expired = self.connection.execute(
                f"UPDATE memory_governance SET status='archived', updated_at=? WHERE status IN ('active','stale') AND expires_at IS NOT NULL AND expires_at<=?{user_sql}",
                [_iso(now), _iso(now), *args],
            ).rowcount
            archived = self.connection.execute(
                f"UPDATE memory_governance SET status='archived', updated_at=? WHERE status='stale' AND stale_at<=?{user_sql}",
                [_iso(now), _iso(now - timedelta(days=90)), *args],
            ).rowcount
            stale = self.connection.execute(
                f"""UPDATE memory_governance SET status='stale', stale_at=?, confidence=confidence*0.95, updated_at=?
                    WHERE status='active' AND COALESCE(last_accessed_at, updated_at)<=? AND importance<0.8{user_sql}""",
                [_iso(now), _iso(now), _iso(now - timedelta(days=30)), *args],
            ).rowcount
        return {"stale": stale, "archived": archived, "expired": expired}

    def audit_log(self, user_id: str, limit: int = 100) -> list[dict[str, Any]]:
        """按时间倒序返回指定用户的治理审计记录。"""

        rows = self.connection.execute("SELECT * FROM memory_audit WHERE user_id=? ORDER BY created_at DESC LIMIT ?", (user_id, limit)).fetchall()
        return [dict(row) for row in rows]

    def export_user(self, user_id: str) -> dict[str, Any]:
        """导出用户的索引事实、主记录、版本、证据和审计数据。"""

        memories = _results(self.mem0.get_all(filters={"user_id": user_id}, top_k=1000, show_expired=True))
        governance = self.connection.execute("SELECT * FROM memory_governance WHERE user_id=? ORDER BY created_at", (user_id,)).fetchall()
        versions = self.connection.execute("SELECT * FROM memory_versions WHERE user_id=? ORDER BY created_at", (user_id,)).fetchall()
        evidence = self.connection.execute("SELECT * FROM evidence_archive WHERE user_id=? ORDER BY created_at", (user_id,)).fetchall()
        audit = self.connection.execute("SELECT * FROM memory_audit WHERE user_id=? ORDER BY created_at", (user_id,)).fetchall()
        return {
            "user_id": user_id,
            "memories": memories,
            "governance": [dict(row) for row in governance],
            "versions": [dict(row) for row in versions],
            "evidence": [dict(row) for row in evidence],
            "audit": [dict(row) for row in audit],
        }

    def purge_user(self, user_id: str) -> None:
        """彻底清除用户在 Mem0 和治理数据库中的全部数据。"""

        self.mem0.delete_all(user_id=user_id)
        with self._transaction():
            self.connection.execute("DELETE FROM memory_governance WHERE user_id=?", (user_id,))
            self.connection.execute("DELETE FROM memory_versions WHERE user_id=?", (user_id,))
            self.connection.execute("DELETE FROM evidence_archive WHERE user_id=?", (user_id,))
            self.connection.execute("DELETE FROM memory_audit WHERE user_id=?", (user_id,))

    def record_write_skip(self, user_id: str, reason: str) -> None:
        """记录被写入门控拒绝的请求，便于统计和审计。"""

        with self._transaction():
            self._audit_row(user_id, "WRITE_SKIPPED", reason)

    def _record_event(self, item: dict[str, Any], user_id: str, metadata: dict[str, Any], event_time: str | None = None) -> None:
        """把 Mem0 事件同步到主记录、版本链和审计表。"""
        memory_id = str(item.get("id", ""))
        event = str(item.get("event", "NOOP")).upper()
        if not memory_id:
            return
        existing = self._governance(memory_id)
        memory = str(item.get("memory") or (existing["memory"] if existing else ""))
        now = event_time or _iso()
        status = "deleted" if event == "DELETE" else "active"
        importance = min(1.0, max(0.0, float(metadata.get("importance", existing["importance"] if existing else 0.6))))
        confidence = min(1.0, max(0.0, float(metadata.get("confidence", existing["confidence"] if existing else 0.9))))
        tier = str(metadata.get("tier") or (existing["tier"] if existing else "searchable"))
        with self._transaction():
            if event == "NOOP":
                self._audit_row(user_id, event, "mem0_decision", memory_id, item)
                return
            if existing is not None and event in {"UPDATE", "DELETE"}:
                # UPDATE/DELETE 先关闭旧版本，避免同一 memory_id 存在两个 active 窗口。
                self.connection.execute(
                    """UPDATE memory_versions SET valid_to=?, status='superseded'
                    WHERE memory_id=? AND status='active' AND valid_to IS NULL""",
                    (now, memory_id),
                )
            status = "deleted" if event == "DELETE" else "active"
            valid_to = now if event == "DELETE" else None
            self.connection.execute(
                """INSERT INTO memory_governance (
                    memory_id, user_id, memory, scope, scope_id, source, importance, confidence, tier, status,
                    expires_at, valid_from, valid_to, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(memory_id) DO UPDATE SET memory=excluded.memory, scope=excluded.scope,
                    scope_id=excluded.scope_id, source=excluded.source, importance=excluded.importance,
                    confidence=excluded.confidence, tier=excluded.tier, status=excluded.status, expires_at=excluded.expires_at,
                    valid_from=excluded.valid_from, valid_to=excluded.valid_to,
                    updated_at=excluded.updated_at""",
                (
                    memory_id,
                    user_id,
                    memory,
                    metadata.get("scope", "global"),
                    metadata.get("scope_id", ""),
                    metadata.get("source", "explicit"),
                    importance,
                    confidence,
                    tier,
                    status,
                    metadata.get("expires_at"),
                    now,
                    valid_to,
                    now,
                    now,
                ),
            )
            self.connection.execute(
                """INSERT INTO memory_versions
                (version_id, memory_id, user_id, memory, event, valid_from, valid_to, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (str(uuid.uuid4()), memory_id, user_id, memory, event, now, valid_to, "superseded" if event == "DELETE" else "active", now),
            )
            self._audit_row(user_id, event, "mem0_decision", memory_id, item)

    def _archive(self, messages: list[dict[str, str]], user_id: str, thread_id: str, project_id: str = "") -> None:
        """把原始交互写入证据库，但不直接注入模型上下文。"""

        with self._transaction():
            self.connection.execute(
                "INSERT INTO evidence_archive (id, user_id, thread_id, project_id, messages_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), user_id, thread_id, project_id, json.dumps(messages, ensure_ascii=False), _iso()),
            )

    def _bootstrap(self, item: dict[str, Any], user_id: str) -> None:
        """为仅存在于 Mem0 的旧事实补建治理主记录。"""

        metadata = dict(item.get("metadata") or {})
        self._record_event({**item, "event": "SYNC"}, user_id, metadata)

    def _visible(self, row: sqlite3.Row, filters: dict[str, Any], now: datetime) -> bool:
        """判断主记录是否可以进入当前上下文；superseded/deleted 永不放行。"""
        if row["status"] not in {"active", "stale"}:
            return False
        if row["valid_to"] and _datetime(row["valid_to"]) <= now:
            return False
        if row["expires_at"] and _datetime(row["expires_at"]) <= now:
            return False
        if row["scope"] == "project" and row["scope_id"] != str(filters.get("project_id") or ""):
            return False
        if row["scope"] == "session" and row["scope_id"] != str(filters.get("thread_id") or ""):
            return False
        return True

    def _governance(self, memory_id: str) -> sqlite3.Row | None:
        """按 Mem0 事实 ID 查询对应的治理主记录。"""

        return self.connection.execute("SELECT * FROM memory_governance WHERE memory_id=?", (memory_id,)).fetchone()

    @staticmethod
    def _public_governance(row: sqlite3.Row) -> dict[str, Any]:
        """把数据库行转换为可返回给 Agent 的治理字段。"""

        return {
            "id": row["memory_id"],
            "memory": row["memory"],
            "scope": row["scope"],
            "scope_id": row["scope_id"],
            "source": row["source"],
            "importance": row["importance"],
            "confidence": row["confidence"],
            "tier": row["tier"],
            "status": row["status"],
            "valid_from": row["valid_from"],
            "valid_to": row["valid_to"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def _audit_row(
        self,
        user_id: str,
        action: str,
        reason: str,
        memory_id: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        """在当前事务中追加一条不可变审计事件。"""

        self.connection.execute(
            """INSERT INTO memory_audit (
                id, memory_id, user_id, action, detail_json, reason, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (str(uuid.uuid4()), memory_id, user_id, action, json.dumps(detail, ensure_ascii=False, default=str) if detail else None, reason, _iso()),
        )
