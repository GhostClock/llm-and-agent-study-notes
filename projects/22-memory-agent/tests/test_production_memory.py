from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from memory_agent.memory import ProductionMemory

from conftest import FakeMem0, JudgeModel


def exchange(text="持久事实"):
    return [{"role": "user", "content": text}, {"role": "assistant", "content": "已确认"}]


def test_mem0_is_the_fact_engine_and_governance_persists(tmp_path):
    mem0 = FakeMem0()
    path = tmp_path / "governance.sqlite"
    first = ProductionMemory(mem0, path)
    first.add(exchange("我主要用 Python"), "alice", {"thread_id": "day-1"})
    first.connection.close()

    second = ProductionMemory(mem0, path)
    result = second.search("我的编程语言偏好", filters={"user_id": "alice", "thread_id": "day-2"})

    assert mem0.add_calls == 1
    assert result["results"][0]["memory"] == "主要使用 Python"
    assert result["trace"]["mem0_candidates"] == 1


def test_search_score_ignores_confidence_and_access_count(tmp_path):
    memory = ProductionMemory(FakeMem0(), tmp_path / "governance.sqlite")
    item = memory.add(exchange("我主要用 Python"), "alice")["results"][0]
    filters = {"user_id": "alice"}

    baseline = memory.search("编程语言", filters=filters)
    memory.connection.execute(
        "UPDATE memory_governance SET confidence=0.1, access_count=1000 WHERE memory_id=?",
        (item["id"],),
    )
    changed = memory.search("编程语言", filters=filters)

    assert changed["results"][0]["score"] == baseline["results"][0]["score"]
    assert changed["trace"]["weights"] == {"semantic": 0.65, "importance": 0.175, "recency": 0.175}


def test_user_and_project_scope_are_enforced_after_mem0_recall(tmp_path):
    mem0 = FakeMem0()
    memory = ProductionMemory(mem0, tmp_path / "governance.sqlite")
    memory.add(exchange("我主要用 Python"), "alice")
    memory.add(exchange("我主要用 Rust"), "bob")
    memory.add(exchange("回复尽量简短"), "alice", {"project_id": "project-a"})

    same_project = memory.search("偏好", filters={"user_id": "alice", "project_id": "project-a"})
    other_project = memory.search("偏好", filters={"user_id": "alice", "project_id": "project-b"})

    assert {item["memory"] for item in same_project["results"]} == {"主要使用 Python", "回复偏好：简短"}
    assert {item["memory"] for item in other_project["results"]} == {"主要使用 Python"}
    assert all(item["memory"] != "主要使用 Rust" for item in same_project["results"])


def test_mem0_update_decision_creates_version_and_audit_snapshots(tmp_path):
    memory = ProductionMemory(FakeMem0(), tmp_path / "governance.sqlite")
    first = memory.add(exchange("我主要用 Python"), "alice")["results"][0]
    second = memory.add(exchange("我现在主要用 Go"), "alice")["results"][0]

    assert first["id"] == second["id"]
    assert second["event"] == "UPDATE"
    assert memory.get_all(filters={"user_id": "alice"})["results"][0]["memory"] == "主要使用 Go"
    assert [item["event"] for item in memory.get_history(second["id"], "alice")] == ["ADD", "UPDATE"]
    assert {item["action"] for item in memory.audit_log("alice")} >= {"ADD", "UPDATE"}
    versions = [dict(row) for row in memory.connection.execute("SELECT * FROM memory_versions ORDER BY created_at")]
    assert versions[0]["status"] == "superseded"
    assert versions[0]["valid_to"] == versions[1]["valid_from"]
    assert versions[1]["status"] == "active"


def test_delete_closes_active_version_and_hides_fact(tmp_path):
    memory = ProductionMemory(FakeMem0(), tmp_path / "governance.sqlite")
    item = memory.add(exchange("我主要用 Python"), "alice")["results"][0]

    memory.delete(item["id"], user_id="alice")

    version = dict(memory.connection.execute("SELECT * FROM memory_versions ORDER BY created_at DESC").fetchone())
    governance = dict(memory.connection.execute("SELECT * FROM memory_governance").fetchone())
    assert version["status"] == "superseded"
    assert version["valid_to"] is not None
    assert governance["status"] == "deleted"
    assert memory.get_all(filters={"user_id": "alice"})["results"] == []


def test_add_supersedes_semantically_equivalent_active_fact_in_governance(tmp_path):
    class AddOnlyMem0(FakeMem0):
        def add(self, messages, *, user_id=None, metadata=None, **kwargs):
            text = " ".join(message.get("content", "") for message in messages)
            language = "Go" if "go" in text.lower() else "Python"
            item = {"id": str(uuid.uuid4()), "memory": f"主要使用 {language}", "metadata": dict(metadata or {})}
            self.items.setdefault(user_id, []).append(item)
            self.add_calls += 1
            return {"results": [{"id": item["id"], "memory": item["memory"], "event": "ADD"}]}

        def search(self, query, *, top_k=20, filters=None, **kwargs):
            return {"results": [{**item, "score": 0.9} for item in self.items.get((filters or {})["user_id"], [])[:top_k]]}

    memory = ProductionMemory(AddOnlyMem0(), tmp_path / "governance.sqlite", llm=JudgeModel())
    first = memory.add(exchange("我主要用 Python"), "alice")["results"][0]

    changed = memory.add(exchange("我现在主要用 Go"), "alice")["results"][0]

    old = dict(memory.connection.execute("SELECT * FROM memory_governance WHERE memory_id=?", (first["id"],)).fetchone())
    new = dict(memory.connection.execute("SELECT * FROM memory_governance WHERE memory_id=?", (changed["id"],)).fetchone())
    assert old["status"] == "superseded"
    assert old["valid_to"] == new["valid_from"]
    assert new["status"] == "active"
    assert [item["memory"] for item in memory.get_all(filters={"user_id": "alice"})["results"]] == ["主要使用 Go"]


def test_maintenance_stales_then_archives_without_polluting_recall(tmp_path):
    memory = ProductionMemory(FakeMem0(), tmp_path / "governance.sqlite")
    item = memory.add(exchange("回复尽量简短"), "alice")["results"][0]
    old = (datetime.now(timezone.utc) - timedelta(days=31)).isoformat()
    memory.connection.execute("UPDATE memory_governance SET updated_at=? WHERE memory_id=?", (old, item["id"]))

    assert memory.maintain("alice")["stale"] == 1
    stale_at = (datetime.now(timezone.utc) - timedelta(days=91)).isoformat()
    memory.connection.execute("UPDATE memory_governance SET stale_at=? WHERE memory_id=?", (stale_at, item["id"]))
    assert memory.maintain("alice")["archived"] == 1

    assert memory.search("偏好", filters={"user_id": "alice"})["results"] == []


def test_export_and_purge_cover_mem0_and_governance_data(tmp_path):
    mem0 = FakeMem0()
    memory = ProductionMemory(mem0, tmp_path / "governance.sqlite")
    memory.add(exchange("我主要用 Python"), "alice", {"thread_id": "one"})

    exported = memory.export_user("alice")
    assert exported["memories"] and exported["governance"] and exported["versions"] and exported["evidence"] and exported["audit"]
    memory.purge_user("alice")

    assert memory.export_user("alice") == {
        "user_id": "alice",
        "memories": [],
        "governance": [],
        "versions": [],
        "evidence": [],
        "audit": [],
    }


def test_rejected_secret_never_reaches_mem0_or_evidence(tmp_path):
    mem0 = FakeMem0()
    memory = ProductionMemory(mem0, tmp_path / "governance.sqlite")

    memory.add(exchange("我的 password 是 abc"), "alice")
    exported = memory.export_user("alice")

    assert mem0.add_calls == 0
    assert exported["memories"] == []
    assert exported["evidence"] == []
    assert exported["audit"][0]["reason"] == "sensitive_content"


def test_legacy_audit_schema_is_migrated_without_deleting_existing_database(tmp_path):
    path = tmp_path / "legacy.sqlite"
    connection = sqlite3.connect(path)
    connection.execute(
        """CREATE TABLE memory_audit (
            id TEXT PRIMARY KEY,
            memory_id TEXT,
            user_id TEXT NOT NULL,
            action TEXT NOT NULL,
            before_json TEXT,
            after_json TEXT,
            reason TEXT NOT NULL,
            created_at TEXT NOT NULL
        )"""
    )
    connection.close()

    memory = ProductionMemory(FakeMem0(), path)
    result = memory.add(exchange("我主要用 Python"), "alice")

    columns = {row["name"] for row in memory.connection.execute("PRAGMA table_info(memory_audit)")}
    assert "detail_json" in columns
    assert result["results"][0]["event"] == "ADD"
    assert memory.audit_log("alice")[0]["action"] == "ADD"


def test_mem0_v2_native_add_result_is_preserved(tmp_path):
    memory = ProductionMemory(FakeMem0(), tmp_path / "governance.sqlite")

    result = memory.add(exchange("我现在转 Go 了"), "alice")

    assert result["results"][0]["event"] == "ADD"


def test_core_fact_is_tiered_and_served_by_get_core(tmp_path):
    class FixedMem0(FakeMem0):
        def add(self, messages, *, user_id=None, metadata=None, **kwargs):
            self.add_calls += 1
            item = {"id": str(uuid.uuid4()), "memory": "长期目标：成为架构师", "metadata": dict(metadata or {})}
            self.items.setdefault(user_id, []).append(item)
            return {"results": [{"id": item["id"], "memory": item["memory"], "event": "ADD"}]}

    memory = ProductionMemory(FixedMem0(), tmp_path / "governance.sqlite")
    memory.add(exchange("请记住我的长期目标是成为架构师"), "alice")

    row = dict(memory.connection.execute("SELECT * FROM memory_governance").fetchone())
    assert row["tier"] == "core"
    assert memory.get_core(filters={"user_id": "alice"})["results"][0]["memory"] == "长期目标：成为架构师"


def test_searchable_fact_is_not_core(tmp_path):
    memory = ProductionMemory(FakeMem0(), tmp_path / "governance.sqlite")
    memory.add(exchange("我主要用 Python"), "alice")

    assert memory.get_core(filters={"user_id": "alice"})["results"] == []


def test_get_core_respects_budget_and_scope(tmp_path):
    class FixedMem0(FakeMem0):
        def __init__(self):
            super().__init__()
            self.n = 0

        def add(self, messages, *, user_id=None, metadata=None, **kwargs):
            self.add_calls += 1
            self.n += 1
            item = {"id": str(uuid.uuid4()), "memory": f"目标 {self.n}", "metadata": dict(metadata or {})}
            self.items.setdefault(user_id, []).append(item)
            return {"results": [{"id": item["id"], "memory": item["memory"], "event": "ADD"}]}

    memory = ProductionMemory(FixedMem0(), tmp_path / "governance.sqlite")
    for text in ("请记住目标一", "请记住目标二", "请记住目标三", "请记住目标四"):
        memory.add(exchange(text), "alice")

    assert len(memory.get_core(filters={"user_id": "alice"}, limit=2)["results"]) == 2


def test_full_exchange_reaches_mem0_and_is_archived(tmp_path):
    class RecordingMem0(FakeMem0):
        received_messages = None

        def add(self, messages, **kwargs):
            self.received_messages = messages
            return super().add(messages, **kwargs)

    mem0 = RecordingMem0()
    memory = ProductionMemory(mem0, tmp_path / "governance.sqlite")
    messages = exchange("我主要用 Python")

    memory.add(messages, "alice", {"thread_id": "day-1"})

    assert mem0.received_messages == messages
    assert memory.export_user("alice")["evidence"][0]["messages_json"] == (
        '[{"role": "user", "content": "我主要用 Python"}, '
        '{"role": "assistant", "content": "已确认"}]'
    )


def test_search_episodes_returns_prior_thread_and_respects_project(tmp_path):
    memory = ProductionMemory(FakeMem0(), tmp_path / "governance.sqlite")
    memory.add(exchange("我们决定采用 Python"), "alice", {"thread_id": "old", "project_id": "course-a"})
    memory.add(exchange("我们决定采用 Go"), "alice", {"thread_id": "current", "project_id": "course-b"})

    result = memory.search_episodes(
        "之前决定采用什么？",
        filters={"user_id": "alice", "thread_id": "current", "project_id": "course-a"},
    )

    assert len(result["results"]) == 1
    assert result["results"][0]["thread_id"] == "old"
    assert result["results"][0]["messages"][0]["content"] == "我们决定采用 Python"


def test_search_episodes_can_recall_same_thread_mention(tmp_path):
    memory = ProductionMemory(FakeMem0(), tmp_path / "governance.sqlite")
    memory.add(exchange("我们决定采用 Python"), "alice", {"thread_id": "t1"})

    result = memory.search_episodes("上次什么时候采用 Python", filters={"user_id": "alice", "thread_id": "t1"})

    assert len(result["results"]) == 1
    assert result["results"][0]["thread_id"] == "t1"


def test_search_episodes_returns_empty_when_distinctive_term_absent(tmp_path):
    memory = ProductionMemory(FakeMem0(), tmp_path / "governance.sqlite")
    # 只有 Hermes 讨论，没有讨论过「记忆系统」。
    memory.add(exchange("Hermes agent是什么"), "alice", {"thread_id": "t1"})

    result = memory.search_episodes("上次什么时候提到记忆系统", filters={"user_id": "alice", "thread_id": "t2"})

    # 不应拿通用词 agent 的弱匹配充数，返回空更准确。
    assert result["results"] == []
