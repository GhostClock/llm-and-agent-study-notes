import httpx

from memory_agent import tools


def test_get_current_time_returns_iso_like_format():
    import re

    result = tools.get_current_time()
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", result)


def test_web_search_degrades_gracefully_on_network_failure(monkeypatch):
    class Boom:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            raise RuntimeError("no network")

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(httpx, "Client", Boom)
    result = tools.web_search("LangGraph")
    assert "网络暂不可用" in result


def test_web_search_returns_structured_snippets(monkeypatch):
    bing_html = """
    <li class="b_algo"><h2><a href="/ck/a">LangGraph</a></h2><p>一个用于构建有状态代理的库</p></li>
    <li class="b_algo"><h2><a href="/ck/b">LangChain</a></h2><p>用于构建 LLM 应用的框架</p></li>
    """

    class FakeResponse:
        def raise_for_status(self):
            return None

        @property
        def text(self):
            return bing_html

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params):
            return FakeResponse()

    monkeypatch.setattr(httpx, "Client", FakeClient)
    result = tools.web_search("LangGraph")
    assert "LangGraph：一个用于构建有状态代理的库" in result
    assert "LangChain：用于构建 LLM 应用的框架" in result
