from langchain_openai import OpenAIEmbeddings

from memory_agent.agent import MemoryAgent
from memory_agent.memory import ProductionMemory


def test_agent直接持有统一记忆对象(test_model, memory_factory):
    memory = memory_factory()
    agent = MemoryAgent(memory=memory, model=test_model)
    assert agent.memory is memory


def test_统一后端使用mem0和langchain配置(monkeypatch, test_model, tmp_path):
    model = test_model
    captured = {}
    expected = object()

    def fake_from_config(config):
        captured.update(config)
        return expected

    monkeypatch.setattr("memory_agent.agent._create_mem0", fake_from_config)
    monkeypatch.setattr("memory_agent.agent.MEMORY_DB", tmp_path / "governance.sqlite")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test-key")
    memory = MemoryAgent._default_memory(model)

    assert isinstance(memory, ProductionMemory)
    assert memory.mem0 is expected
    assert captured["llm"] == {"provider": "langchain", "config": {"model": model}}
    assert captured["embedder"]["provider"] == "langchain"
    embedding_model = captured["embedder"]["config"]["model"]
    assert embedding_model.check_embedding_ctx_length is False
    assert embedding_model.tiktoken_enabled is False
    assert captured["vector_store"]["provider"] == "qdrant"


def test_dashscope_embedding发送原始字符串而不是token_id():
    class FakeClient:
        def __init__(self):
            self.input = None

        def create(self, *, input, **kwargs):
            self.input = input
            return {"data": [{"embedding": [0.1, 0.2]}]}

    client = FakeClient()
    embeddings = OpenAIEmbeddings(
        client=client,
        async_client=client,
        api_key="test",
        model="text-embedding-v4",
        dimensions=1024,
        check_embedding_ctx_length=False,
        tiktoken_enabled=False,
    )

    assert embeddings.embed_query("我的偏好") == [0.1, 0.2]
    assert client.input == ["我的偏好"]
