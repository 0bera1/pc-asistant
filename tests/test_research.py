import time
from threading import Event
from unittest.mock import Mock
import pytest
from app import research
from app.quick import route_task


@pytest.mark.parametrize("task, topic", [
    ("Kapadokya’yı araştır.", "Kapadokya"),
    ("İnternette güneş enerjisi hakkında araştır", "güneş enerjisi"),
    ("Şunu araştır: İstanbul tarihi", "İstanbul tarihi"),
    ("Google'da İzmir'i araştırır mısın?", "İzmir"),
    ("Bunu araştır ve özetle", ""),
    ("Bana kuantum bilgisayarları araştırıp özetle", "kuantum bilgisayarları"),
])
def test_research_request(task, topic):
    item = route_task(task)
    if topic:
        assert item.action == "research" and item.params["query"] == topic
    else:
        assert item.action == "reply"


@pytest.mark.parametrize("url", ["file:///tmp", "http://example.org", "https://127.0.0.1/",
                                 "https://[::1]/", "https://foo@127.0.0.1/"])
def test_public_only(url):
    with pytest.raises(ValueError):
        research.public_host(url)


def test_pages_and_stop(monkeypatch):
    links = ["https://example.org/a","https://example.org/b","https://example.com/c"]
    monkeypatch.setattr(research, "candidates", lambda q,c: [("Test", link) for link in links])
    monkeypatch.setattr(research, "public_host", lambda u: u.split("/")[2])
    monkeypatch.setattr(research, "fetch", lambda url,check,html: (url,"<script>hidden</script><p>"+ "Test metni "*12+"</p>"))
    stop = Event()
    monkeypatch.setattr(stop,"wait",lambda n:None)
    shown = []
    summary = Mock(return_value="done")
    answer,sources = research.run("Test",shown.append,Mock(),summary,stop,time.monotonic()+20)
    assert answer == "done" and len(sources)==2
    assert shown[1:]==[links[0],links[2]]
    assert all("hidden" not in s["text"] for s in sources)
    stop.clear()
    def cancel(url):
        stop.set()
    with pytest.raises(InterruptedError):
        research.run("Test",cancel,Mock(),summary,stop,time.monotonic()+20)
    summary.assert_called_once()
